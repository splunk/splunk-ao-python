import asyncio
import json
import os
import uuid
from typing import Any
from unittest.mock import MagicMock, Mock, patch

import agents.tracing as agents_tracing
import httpx
import pytest
import respx
import vcr
from agents import (
    Agent,
    CodeInterpreterTool,
    GuardrailFunctionOutput,
    InputGuardrail,
    InputGuardrailTripwireTriggered,
    Runner,
    set_trace_processors,
)
from agents.tracing import ResponseSpanData, agent_span, function_span, generation_span, response_span
from opentelemetry import trace as otel_trace
from opentelemetry.sdk.trace import ReadableSpan
from pydantic import BaseModel
from pytest import MonkeyPatch, mark

from galileo_core.schemas.logging.span import LlmSpan, ToolSpan
from splunk_ao import get_tracing_headers, simulations, splunk_ao_context
from splunk_ao.exporter.span_transform import copy_span_for_export
from splunk_ao.handlers.openai_agents import SplunkAOTracingProcessor
from splunk_ao.logger.logger import SplunkAOLogger
from splunk_ao.schema.handlers import Node
from splunk_ao.schema.simulations import SimulationSession
from splunk_ao.utils.openai_agents import _extract_llm_data, _parse_usage
from splunk_ao.utils.singleton import SplunkAOLoggerSingleton
from tests.testutils.setup import setup_mock_logstreams_client, setup_mock_projects_client, setup_mock_traces_client


class RecordingSink:
    def __init__(self) -> None:
        self.spans: list[ReadableSpan] = []
        self.force_flush_calls = 0

    def emit(self, span: ReadableSpan) -> None:
        self.spans.append(span)

    def force_flush(self) -> bool:
        self.force_flush_calls += 1
        return True

    def shutdown(self) -> None:
        return None


def _trace_state(processor: SplunkAOTracingProcessor, trace_id: str) -> Any:
    return processor._trace_states[trace_id]


def test_openai_agents_children_enqueue_before_trace_end() -> None:
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    trace = MagicMock(trace_id="trace-id", name="Agent trace", metadata={})
    root = Node(
        node_type="workflow",
        run_id="root-span-id",
        parent_run_id="trace-id",
        span_params={
            "input": "question",
            "name": "agent root",
            "start_time_iso": "2025-01-01T00:00:00+00:00",
            "status_code": 200,
        },
    )
    child = Node(
        node_type="llm",
        run_id="child-span-id",
        parent_run_id="root-span-id",
        span_params={
            "input": "prompt",
            "name": "model call",
            "start_time_iso": "2025-01-01T00:00:01+00:00",
            "model": "model",
            "status_code": 200,
        },
    )
    try:
        processor.on_trace_start(trace)
        state = _trace_state(processor, trace.trace_id)
        state.nodes[str(root.run_id)] = root
        state.nodes[trace.trace_id].children.append(str(root.run_id))
        processor._start_owned_root(root, state)
        processor._start_incremental_span(root, state)
        state.nodes[str(child.run_id)] = child
        root.children.append(str(child.run_id))
        processor._start_incremental_span(child, state)

        child.span_params.update(output="answer", duration_ns=10)
        processor._finish_incremental_span(child, state)

        assert [(span.attributes or {}).get("gen_ai.operation.name") for span in sink.spans] == ["chat"]
        assert str(root.run_id) in state.active_steps
        assert sink.force_flush_calls == 0

        root.span_params.update(output="answer", duration_ns=20)
        processor._finish_incremental_span(root, state)
        processor.on_trace_end(trace)

        assert [(span.attributes or {}).get("gen_ai.operation.name") for span in sink.spans] == [
            "chat",
            "invoke_workflow",
        ]
        assert sink.spans[0].parent == sink.spans[1].context
        assert sink.force_flush_calls == 0
    finally:
        logger.terminate()


def test_workflow_span_input_falls_back_to_user_message() -> None:
    # Given: a trace with an agent (workflow) span wrapping an LLM span
    # When: the LLM span carries system + user messages and the workflow span has no input
    # Then: the workflow span's gen_ai.input.messages reflects the user message, not the system prompt
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_wf_input") as openai_trace:
            with agent_span("SupportAgent", span_id="span_wf", parent=openai_trace) as root_span:
                with generation_span(
                    input=[
                        {"role": "system", "content": "You are a support agent."},
                        {"role": "user", "content": "Look up customer CUST-123"},
                    ],
                    output=[{"role": "assistant", "content": "Found it."}],
                    model="gpt-4",
                    span_id="span_llm",
                    parent=root_span,
                ):
                    pass

        workflow_span = next(
            s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "invoke_workflow"
        )
        input_messages = (workflow_span.attributes or {}).get("gen_ai.input.messages", "")
        assert "Look up customer CUST-123" in input_messages
        assert "You are a support agent." not in input_messages
    finally:
        set_trace_processors([])
        logger.terminate()


def test_llm_span_input_output_not_double_encoded() -> None:
    # Given: a generation span with structured message list input/output
    # When: the span is processed
    # Then: chat span input contains multiple messages (not a single JSON-encoded string)
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_llm_io") as openai_trace:
            with agent_span("Agent", span_id="span_agent", parent=openai_trace) as root_span:
                with generation_span(
                    input=[
                        {"role": "system", "content": "You are helpful."},
                        {"role": "user", "content": "What is the capital of France?"},
                    ],
                    output=[{"role": "assistant", "content": "Paris."}],
                    model="gpt-4",
                    span_id="span_gen",
                    parent=root_span,
                ):
                    pass

        llm_span = next(s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "chat")
        input_messages = json.loads((llm_span.attributes or {}).get("gen_ai.input.messages", "[]"))
        assert len(input_messages) == 2
        assert input_messages[0]["role"] == "system"
        assert input_messages[1]["role"] == "user"
        output_messages = json.loads((llm_span.attributes or {}).get("gen_ai.output.messages", "[]"))
        assert output_messages[0]["role"] == "assistant"
        assert "Paris." in str(output_messages[0])
    finally:
        set_trace_processors([])
        logger.terminate()


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_ingestion_hook_root_input_falls_back_to_user_message(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    # Given: the ingestion-hook path, where the root workflow span starts with a placeholder input
    # When: an LLM span carrying the user message runs and the trace is committed
    # Then: the committed root span's input is the user message, not "<Type> Step"
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_hook_input") as openai_trace:
            with agent_span("SupportAgent", parent=openai_trace) as root_span:
                with generation_span(
                    input=[
                        {"role": "system", "content": "You are a support agent."},
                        {"role": "user", "content": "Look up customer CUST-123"},
                    ],
                    output=[{"role": "assistant", "content": "Found it."}],
                    model="gpt-4",
                    parent=root_span,
                ):
                    pass

        root_workflow = logger.traces[0].spans[0]
        assert root_workflow.input == "Look up customer CUST-123"
    finally:
        set_trace_processors([])
        logger.terminate()


def test_responses_api_tool_turn_exports_messages_and_workflow_io() -> None:
    # Given: a second-turn response span (the SDK's default Responses API path) after one tool call,
    # with input and response set after the span starts, as OpenAIResponsesModel does
    # When: the trace completes
    # Then: the chat span exports user/assistant/tool messages and an assistant reply, and the
    # workflow span shows the user prompt as input and the reply as text output
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    response = MagicMock()
    response.output = [
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Acme Corp."}]},
    ]
    response.model = "gpt-5.1"
    response.temperature = None
    response.usage = None
    response.error = None
    response.instructions = None
    response.model_dump.return_value = {}
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_responses_tool_turn") as openai_trace:
            with agent_span("SupportAgent", parent=openai_trace) as root_span:
                with response_span(parent=root_span) as span:
                    span.span_data.input = [
                        {"role": "user", "content": "Look up customer CUST-123"},
                        {"type": "function_call", "call_id": "c1", "name": "get_customer", "arguments": "{}"},
                        {"type": "function_call_output", "call_id": "c1", "output": '{"name": "Acme"}'},
                    ]
                    span.span_data.response = response

        chat = next(s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "chat")
        input_messages = json.loads(chat.attributes["gen_ai.input.messages"])
        assert [m["role"] for m in input_messages] == ["user", "assistant", "tool"]
        assert input_messages[1]["parts"][0]["type"] == "tool_call"
        assert input_messages[2]["parts"][0]["type"] == "tool_call_response"
        output_messages = json.loads(chat.attributes["gen_ai.output.messages"])
        assert output_messages[0]["parts"] == [{"type": "text", "content": "Acme Corp."}]

        workflow = next(s for s in sink.spans if s.name == "invoke_workflow SupportAgent")
        assert "Look up customer CUST-123" in workflow.attributes["gen_ai.input.messages"]
        workflow_output = json.loads(workflow.attributes["gen_ai.output.messages"])
        assert workflow_output[0]["parts"] == [{"type": "text", "content": "Acme Corp."}]
    finally:
        set_trace_processors([])
        logger.terminate()


def test_responses_api_tool_output_with_image_exports_content_blocks() -> None:
    # Given: a tool result (function_call_output) whose output is a list of parts - text and a
    #   base64 image, as the Agents SDK produces for multimodal tool results
    # When: the trace completes
    # Then: the exported chat span's tool message holds content blocks, not a JSON dump of the
    #   whole list (including the base64 payload as text) - end-to-end, not just at the normalizer
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    response = MagicMock()
    response.output = [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "ok"}]}]
    response.model = "gpt-5.1"
    response.temperature = None
    response.usage = None
    response.error = None
    response.instructions = None
    response.model_dump.return_value = {}
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_tool_output_image") as openai_trace:
            with agent_span("SupportAgent", parent=openai_trace) as root_span:
                with response_span(parent=root_span) as span:
                    span.span_data.input = [
                        {"role": "user", "content": "Show me the chart"},
                        {"type": "function_call", "call_id": "c1", "name": "get_chart", "arguments": "{}"},
                        {
                            "type": "function_call_output",
                            "call_id": "c1",
                            "output": [
                                {"type": "input_text", "text": "Here is the chart."},
                                {"type": "input_image", "image_url": "data:image/png;base64,AAAA"},
                            ],
                        },
                    ]
                    span.span_data.response = response

        chat = next(s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "chat")
        input_messages = json.loads(chat.attributes["gen_ai.input.messages"])
        tool_message = next(m for m in input_messages if m["role"] == "tool")
        tool_response_parts = tool_message["parts"][0]["response"]
        # Structured text + data parts, not the whole list dumped as one JSON text blob.
        assert [p["type"] for p in tool_response_parts] == ["text", "data"]
        assert tool_response_parts[1]["modality"] == "image"
        assert "input_image" not in str(tool_response_parts[0])
    finally:
        set_trace_processors([])
        logger.terminate()


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_ingestion_hook_keeps_multimodal_llm_input(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    # Given: the ingestion-hook path and a user message with text and an image
    # When: the trace is committed
    # Then: the LLM span keeps text and image content blocks instead of a JSON dump of the message
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_hook_multimodal") as openai_trace:
            with agent_span("Agent", parent=openai_trace) as root_span:
                with generation_span(
                    input=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": "What is this?"},
                                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                            ],
                        }
                    ],
                    output=[{"role": "assistant", "content": "A cat."}],
                    model="gpt-4",
                    parent=root_span,
                ):
                    pass

        llm_span = logger.traces[0].spans[0].spans[0]
        assert [block.type for block in llm_span.input[0].content] == ["text", "data"]
        assert llm_span.input[0].content[1].modality == "image"
    finally:
        set_trace_processors([])
        logger.terminate()


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_ingestion_hook_llm_span_with_no_output_does_not_crash_trace(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    # Given: the ingestion-hook path and a generation span that ends with no output set
    #   (e.g. the model call errored before GenerationSpanData.output was populated)
    # When: the trace is committed
    # Then: the trace completes instead of failing - LoggedLlmSpan(output=...) requires a LoggedMessage
    #   and raises on a bare None reaching it
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_hook_no_output") as openai_trace:
            with agent_span("Agent", parent=openai_trace) as root_span:
                with generation_span(input=[{"role": "user", "content": "Hi"}], model="gpt-4", parent=root_span):
                    pass

        llm_span = logger.traces[0].spans[0].spans[0]
        assert llm_span.output.content == ""
    finally:
        set_trace_processors([])
        logger.terminate()


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_ingestion_hook_builds_responses_llm_span_with_tool_messages(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    # Given: the ingestion-hook path and a Responses API span with a tool call and tool result
    #   (only the Chat Completions path was covered on this path before)
    # When: the trace is committed
    # Then: the LLM span (LoggedLlmSpan) holds the tool-call/tool-result messages with their own
    #   roles and the assistant reply text, built without crashing
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    response = MagicMock()
    response.output = [
        {"type": "reasoning", "id": "rs_1", "summary": []},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Acme Corp."}]},
    ]
    response.model = "gpt-5.1"
    response.temperature = None
    response.usage = None
    response.error = None
    response.instructions = None
    response.model_dump.return_value = {}
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_hook_responses_tool_turn") as openai_trace:
            with agent_span("SupportAgent", parent=openai_trace) as root_span:
                with response_span(parent=root_span) as span:
                    span.span_data.input = [
                        {"role": "user", "content": "Look up customer CUST-123"},
                        {"type": "function_call", "call_id": "c1", "name": "get_customer", "arguments": "{}"},
                        {"type": "function_call_output", "call_id": "c1", "output": '{"name": "Acme"}'},
                    ]
                    span.span_data.response = response

        llm_span = logger.traces[0].spans[0].spans[0]
        assert [m.role.value for m in llm_span.input] == ["user", "assistant", "tool"]
        assert llm_span.output.content == "Acme Corp."
    finally:
        set_trace_processors([])
        logger.terminate()


def test_openai_agents_public_tracing_lifecycle_exports_and_cleans_state() -> None:
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Agent trace", trace_id="trace_public") as openai_trace:
            with agent_span("Research agent", span_id="span_root", parent=openai_trace) as root_span:
                with function_span("Search", input="question", output="result", parent=root_span):
                    pass
                with generation_span(
                    input=[{"role": "user", "content": "question"}],
                    output=[{"role": "assistant", "content": "answer"}],
                    model="test-model",
                    span_id="span_child",
                    parent=root_span,
                ):
                    pass

        assert [(span.attributes or {}).get("gen_ai.operation.name") for span in sink.spans] == [
            "execute_tool",
            "chat",
            "invoke_workflow",
        ]
        tool, model, root = sink.spans
        assert tool.parent == model.parent == root.context
        assert tool.attributes["splunk_ao.span.name"] == "Search"
        assert root.attributes["splunk_ao.span.name"] == "Research agent"
        assert "splunk_ao.span.name" not in model.attributes
        assert processor._trace_states == {}
    finally:
        set_trace_processors([])
        logger.terminate()


@pytest.mark.parametrize("explicit_logger", [False, True])
def test_openai_agents_simulation_routes_default_logger_at_trace_start(
    monkeypatch: MonkeyPatch, explicit_logger: bool
) -> None:
    # Given: a processor registered before any simulation starts.
    session = SimulationSession(
        project_id=uuid.uuid4(),
        project_name="Simulation project",
        scenario_id=uuid.uuid4(),
        scenario_name="Simulation scenario",
        simulation_run_id=uuid.uuid4(),
        simulation_session_id=uuid.uuid4(),
        agent_stream_id=uuid.uuid4(),
        agent_stream_name="Simulations",
    )
    default_sink, simulation_sink = RecordingSink(), RecordingSink()
    default_logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=default_sink)
    simulation_logger = SplunkAOLogger(
        project_id=str(session.project_id), agent_stream_id=str(session.agent_stream_id), _sink=simulation_sink
    )

    def get_logger(**kwargs: Any) -> SplunkAOLogger:
        if kwargs["project_id"] is None:
            return default_logger
        assert kwargs["project_id"] == str(session.project_id)
        assert kwargs["agent_stream_id"] == str(session.agent_stream_id)
        return simulation_logger

    resolve_logger = Mock(side_effect=get_logger)
    # Patch the shared instance: an earlier fixture can leave a bound `get` on it that hides a class patch.
    monkeypatch.setattr(SplunkAOLoggerSingleton(), "get", resolve_logger)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=default_logger if explicit_logger else None)
    set_trace_processors([processor])
    try:
        # When: a simulation trace and a later ordinary trace each finish.
        with simulations.session_context(session), agents_tracing.trace("Simulation trace") as simulation_trace:
            with agent_span("Simulation agent", parent=simulation_trace) as root:
                with (
                    splunk_ao_context(project="Default project", agent_stream="Default stream"),
                    function_span("Lookup", parent=root),
                ):
                    pass
        with agents_tracing.trace("Ordinary trace") as ordinary_trace:
            with agent_span("Ordinary agent", parent=ordinary_trace):
                pass
        simulation_flushes = simulation_sink.force_flush_calls
        default_flushes = default_sink.force_flush_calls
        processor.force_flush()

        # Then: the full simulation trace uses one destination and carries its session IDs.
        if explicit_logger:
            tool, root, ordinary = default_sink.spans
            assert simulation_sink.spans == []
            assert resolve_logger.call_count == 1
        else:
            tool, root = simulation_sink.spans
            (ordinary,) = default_sink.spans
            assert resolve_logger.call_count == 3
            assert simulation_flushes == 1
            assert simulation_sink.force_flush_calls == simulation_flushes + 1
        assert default_sink.force_flush_calls == default_flushes + 1
        assert tool.parent == root.context
        for span in (tool, root):
            assert span.attributes is not None
            assert span.attributes["gen_ai.conversation.id"] == str(session.simulation_session_id)
            assert span.attributes["splunk_ao.simulation.run_id"] == str(session.simulation_run_id)
            assert span.attributes["splunk_ao.simulation.scenario_id"] == str(session.scenario_id)
            exported = copy_span_for_export(span, route_simulations=True)
            assert exported.resource.attributes["splunk_ao.project.id"] == str(session.project_id)
            assert exported.resource.attributes["splunk_ao.logstream.id"] == str(session.agent_stream_id)
        assert ordinary.attributes is not None
        assert "splunk_ao.simulation.run_id" not in ordinary.attributes
        assert ordinary.resource.attributes["splunk_ao.project.id"] == "project-id"
        assert ordinary.resource.attributes["splunk_ao.logstream.id"] == "stream-id"
        assert processor._trace_states == {}
    finally:
        set_trace_processors([])
        simulation_logger.terminate()
        default_logger.terminate()


@pytest.mark.asyncio
async def test_openai_agents_completion_in_copied_task_releases_original_context() -> None:
    # Given: the independent OpenAI Agents processor shares logger context helpers.
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    baseline = otel_trace.get_current_span().get_span_context()
    set_trace_processors([processor])
    try:
        for turn in range(2):
            framework_trace = agents_tracing.trace("Agent trace", trace_id=f"trace_copied_{turn}")
            framework_trace.start()
            root = agent_span("agent", span_id=f"span_copied_{turn}", parent=framework_trace)
            root.start()

            async def finish(agent: Any = root, owner: Any = framework_trace) -> None:
                agent.finish()
                owner.finish()

            # When: framework completion happens in a copied execution context.
            await asyncio.create_task(finish())

            # Then: the original task restores its caller and the processor is reusable.
            assert otel_trace.get_current_span().get_span_context() == baseline
            assert logger.current_parent() is None
            assert processor._trace_states == {}
        assert len(sink.spans) == 2
        assert sink.spans[0].context.trace_id != sink.spans[1].context.trace_id
    finally:
        set_trace_processors([])
        logger.terminate()


@pytest.mark.asyncio
async def test_openai_agents_concurrent_public_traces_keep_state_isolated() -> None:
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    first_started = asyncio.Event()
    second_started = asyncio.Event()

    async def run_trace(label: str, own_started: asyncio.Event, other_started: asyncio.Event) -> None:
        with agents_tracing.trace(f"{label} trace", trace_id=f"trace_{label}") as openai_trace:
            with agent_span(f"{label} agent", span_id=f"span_{label}_root", parent=openai_trace) as root_span:
                own_started.set()
                await other_started.wait()
                with generation_span(
                    input=[{"role": "user", "content": label}],
                    output=[{"role": "assistant", "content": f"{label} answer"}],
                    model="test-model",
                    span_id=f"span_{label}_child",
                    parent=root_span,
                ):
                    pass

    set_trace_processors([processor])
    try:
        await asyncio.gather(
            run_trace("first", first_started, second_started), run_trace("second", second_started, first_started)
        )

        roots = [
            span for span in sink.spans if (span.attributes or {}).get("gen_ai.operation.name") == "invoke_workflow"
        ]
        children = [span for span in sink.spans if (span.attributes or {}).get("gen_ai.operation.name") == "chat"]
        assert len(roots) == len(children) == 2
        child_parents = {
            (child.parent.trace_id, child.parent.span_id) for child in children if child.parent is not None
        }
        root_contexts = {(root.context.trace_id, root.context.span_id) for root in roots}
        assert child_parents == root_contexts
        assert len({root.context.trace_id for root in roots}) == 2
        assert processor._trace_states == {}
    finally:
        set_trace_processors([])
        logger.terminate()


class HomeworkOutput(BaseModel):
    is_homework: bool
    reasoning: str


guardrail_agent = Agent(
    name="Guardrail check", instructions="Check if the user is asking about homework.", output_type=HomeworkOutput
)

math_tutor_agent = Agent(
    name="Math Tutor",
    handoff_description="Specialist agent for math questions",
    instructions="You provide help with math problems. Explain your reasoning at each step and include examples",
)

history_tutor_agent = Agent(
    name="History Tutor",
    handoff_description="Specialist agent for historical questions",
    instructions="You provide assistance with historical queries. Explain important events and context clearly.",
)


async def homework_guardrail(ctx, agent, input_data):
    result = await Runner.run(guardrail_agent, input_data, context=ctx.context)
    final_output = result.final_output_as(HomeworkOutput)
    return GuardrailFunctionOutput(output_info=final_output, tripwire_triggered=not final_output.is_homework)


triage_agent = Agent(
    name="Triage Agent",
    instructions="You determine which agent to use based on the user's homework question",
    handoffs=[history_tutor_agent, math_tutor_agent],
    input_guardrails=[InputGuardrail(guardrail_function=homework_guardrail)],
)

os.environ["OPENAI_API_KEY"] = "sk-test"


@pytest.mark.skip("flaky test")
@mark.asyncio
@vcr.use_cassette(
    "tests/fixtures/openai_agents_complex.yaml",
    filter_headers=["authorization"],
    decode_compressed_response=True,
    record_mode=vcr.mode.NEW_EPISODES,
)
@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
async def test_complex_agent(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock, monkeypatch: MonkeyPatch
) -> None:
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    splunk_ao_logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    gp = SplunkAOTracingProcessor(splunk_ao_logger=splunk_ao_logger, flush_on_trace_end=False)
    set_trace_processors([gp])
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    with pytest.raises(InputGuardrailTripwireTriggered):
        await Runner.run(triage_agent, "who was the first president of the united states?")
        await Runner.run(triage_agent, "what is life")

    traces = splunk_ao_logger.traces
    assert len(traces) == 2
    spans = traces[0].spans
    assert len(spans) == 2


@mark.asyncio
@vcr.use_cassette(
    "tests/fixtures/openai_agents.yaml",
    filter_headers=["authorization"],
    decode_compressed_response=True,
    record_mode=vcr.mode.NEW_EPISODES,
)
@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
async def test_simple_agent(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock, monkeypatch: MonkeyPatch
) -> None:
    mock_traces_client_instance = setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)

    async def capture_payload(payload):
        await mock_traces_client_instance.ingest_traces(payload)

    splunk_ao_logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=capture_payload)
    gp = SplunkAOTracingProcessor(splunk_ao_logger=splunk_ao_logger, flush_on_trace_end=False)
    set_trace_processors([gp])
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    agent = Agent(name="Assistant", instructions="You are the worlds best assistant.")
    result = await Runner.run(agent, "Write a haiku about recursion in programming.")
    assert result
    traces = splunk_ao_logger.traces
    assert len(traces) == 1
    trace = traces[0]
    for span in trace.spans:
        assert span.status_code != 500
        assert span.metrics.duration_ns
        assert span.metrics.duration_ns > 0

    splunk_ao_logger.flush()
    payload = mock_traces_client_instance.ingest_traces.call_args[0][0]
    assert len(payload.traces) == 1
    assert len(payload.traces[0].spans) == 1


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_processor_marks_direct_trace_child_agent(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    """The processor inherits native root semantics without an OpenAI API call."""
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test")
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    logger.start_trace(input="input")
    trace = MagicMock(trace_id="trace-id", name="Agent trace", metadata={})
    processor.on_trace_start(trace)
    state = _trace_state(processor, trace.trace_id)

    processor._log_node_tree(
        Node(
            node_type="agent",
            run_id=uuid.uuid4(),
            span_params={
                "input": "input",
                "output": "output",
                "name": "Agent step",
                "start_time_iso": "2025-01-01T00:00:00+00:00",
            },
        ),
        state,
    )
    assert logger.traces[0].spans[0].conversation_root is True

    logger.conclude(output="output")


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_commit_failure_concludes_handler_owned_trace(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test")
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger)
    trace = MagicMock(trace_id="trace-id", name="Agent trace", metadata={})
    processor.on_trace_start(trace)
    state = _trace_state(processor, trace.trace_id)
    owned_trace = state.owned_trace

    with patch.object(processor, "_commit_trace", side_effect=RuntimeError("conversion failed")):
        processor.on_trace_end(trace)

    assert logger.current_parent() is None
    assert owned_trace.status_code == 500
    assert processor._trace_states == {}


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_commit_failure_preserves_caller_owned_trace(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test")
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger)
    caller_trace = logger.start_trace(input="request", name="caller")
    trace = MagicMock(trace_id="trace-id", name="Agent trace", metadata={})
    processor.on_trace_start(trace)

    with patch.object(processor, "_commit_trace", side_effect=RuntimeError("conversion failed")):
        processor.on_trace_end(trace)

    assert logger.current_parent() is caller_trace
    assert processor._trace_states == {}
    logger.conclude(output="done")


@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
def test_openai_agents_live_root_is_used_for_outbound_context_and_commit(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock
) -> None:
    setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)
    logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=lambda _: None)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger)
    trace = MagicMock(trace_id="trace-id", name="Agent trace", metadata={})
    processor.on_trace_start(trace)
    state = _trace_state(processor, trace.trace_id)
    node = Node(
        node_type="agent",
        run_id="root-span-id",
        parent_run_id="trace-id",
        span_params={
            "input": "question",
            "output": "answer",
            "name": "Agent root",
            "start_time_iso": "2025-01-01T00:00:00+00:00",
            "duration_ns": 10,
            "status_code": 200,
        },
    )
    state.nodes[str(node.run_id)] = node
    state.nodes[trace.trace_id].children.append(str(node.run_id))
    processor._start_owned_root(node, state)
    live_root = state.owned_root
    live_context = logger._otel_ids[live_root.id].span_context

    headers = get_tracing_headers()
    processor.on_trace_end(trace)

    assert headers["traceparent"].split("-")[2] == format(live_context.span_id, "016x")
    assert logger.traces[0].spans == [live_root]
    assert logger.current_parent() is None
    logger.terminate()


def _create_mock_response_with_tools(tool_calls: list[dict]) -> dict:
    """Create a mock OpenAI API response with embedded tool calls."""
    return {
        "id": "resp_test123",
        "object": "response",
        "created_at": 1743431972,
        "status": "completed",
        "error": None,
        "incomplete_details": None,
        "instructions": None,
        "max_output_tokens": None,
        "tools": [],
        "tool_choice": "auto",
        "text": {"format": {"type": "text"}},
        "parallel_tool_calls": True,
        "previous_response_id": None,
        "reasoning": {"effort": None, "summary": None},
        "service_tier": "default",
        "metadata": {},
        "model": "gpt-4.1",
        "temperature": 0.7,
        "top_p": 1.0,
        "truncation": "disabled",
        "usage": {
            "input_tokens": 20,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 50,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": 70,
        },
        "output": [
            *tool_calls,
            {
                "id": "msg_test123",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": "Task completed.", "annotations": [], "logprobs": []}],
            },
        ],
    }


def _find_llm_spans(spans):
    llm_spans = []
    for span in spans:
        if isinstance(span, LlmSpan):
            llm_spans.append(span)
        if hasattr(span, "spans") and span.spans:
            llm_spans.extend(_find_llm_spans(span.spans))
    return llm_spans


def _find_tool_spans(spans):
    tool_spans = []
    for span in spans:
        if isinstance(span, ToolSpan):
            tool_spans.append(span)
        if hasattr(span, "spans") and span.spans:
            tool_spans.extend(_find_tool_spans(span.spans))
    return tool_spans


@mark.asyncio
@patch("splunk_ao.logger.logger.AgentStreams")
@patch("splunk_ao.logger.logger.Projects")
@patch("splunk_ao.logger.logger.Traces")
async def test_pre_built_tools_multiple_types(
    mock_traces_client: Mock, mock_projects_client: Mock, mock_logstreams_client: Mock, monkeypatch: MonkeyPatch
) -> None:
    """
    Test pre-built tools extraction: Multiple tool types (code_interpreter, file_search, web_search).
    """
    mock_traces_client_instance = setup_mock_traces_client(mock_traces_client)
    setup_mock_projects_client(mock_projects_client)
    setup_mock_logstreams_client(mock_logstreams_client)

    async def capture_payload(payload):
        await mock_traces_client_instance.ingest_traces(payload)

    splunk_ao_logger = SplunkAOLogger(project="test", agent_stream="test", ingestion_hook=capture_payload)
    gp = SplunkAOTracingProcessor(splunk_ao_logger=splunk_ao_logger, flush_on_trace_end=False)
    set_trace_processors([gp])
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    tool_calls = [
        {
            "id": "ci_test123",
            "type": "code_interpreter_call",
            "code": "sum(range(1, 101))",
            "container_id": "cntr_test123",
            "status": "completed",
            "outputs": [{"type": "logs", "logs": "5050"}],
        },
        {
            "id": "fs_test123",
            "type": "file_search_call",
            "queries": ["test query"],
            "status": "completed",
            "results": [{"file_id": "file_123", "score": 0.95}],
        },
        {
            "id": "ws_test123",
            "type": "web_search_call",
            "action": {"type": "search", "query": "Python programming"},
            "status": "completed",
        },
    ]

    mock_response_data = _create_mock_response_with_tools(tool_calls)

    with respx.mock(base_url="https://api.openai.com") as respx_mock:
        respx_mock.post("/v1/responses").mock(return_value=httpx.Response(200, json=mock_response_data))
        agent = Agent(
            name="Assistant",
            instructions="You are a helpful assistant.",
            tools=[CodeInterpreterTool(tool_config={"type": "code_interpreter", "container": {"type": "auto"}})],
        )

        result = await Runner.run(agent, "Test multiple tools.")
        assert result

    traces = splunk_ao_logger.traces
    assert len(traces) == 1

    llm_spans = _find_llm_spans(traces[0].spans)
    assert len(llm_spans) > 0

    spans_with_tools = [span for span in llm_spans if span.tools and len(span.tools) > 0]
    assert len(spans_with_tools) > 0, "Expected at least one LLM span with embedded tools extracted"

    all_tools = []
    for span in spans_with_tools:
        all_tools.extend(span.tools)

    assert len(all_tools) == 3, (
        f"Expected 3 tools, got {len(all_tools)}: {[t.get('tool_call_type') for t in all_tools]}"
    )

    tool_types = {tool.get("tool_call_type") for tool in all_tools}
    assert "code_interpreter_call" in tool_types, f"Missing code_interpreter_call. Found: {tool_types}"
    assert "file_search_call" in tool_types, f"Missing file_search_call. Found: {tool_types}"
    assert "web_search_call" in tool_types, f"Missing web_search_call. Found: {tool_types}"

    tools_by_type = {tool.get("tool_call_type"): tool for tool in all_tools}

    ci_tool = tools_by_type["code_interpreter_call"]
    assert ci_tool["function"]["name"] == "code_interpreter"
    assert ci_tool["tool_call_id"] == "ci_test123"

    fs_tool = tools_by_type["file_search_call"]
    assert fs_tool["function"]["name"] == "file_search"
    assert fs_tool["tool_call_id"] == "fs_test123"

    ws_tool = tools_by_type["web_search_call"]
    assert ws_tool["function"]["name"] == "web_search"
    assert ws_tool["tool_call_id"] == "ws_test123"

    for tool in all_tools:
        assert all(
            key in tool
            for key in ("type", "function", "tool_call_id", "tool_call_input", "tool_call_output", "tool_call_status")
        )

    assert len(spans_with_tools) > 0, "Expected at least one LLM span with tools"

    splunk_ao_logger.flush()
    payload = mock_traces_client_instance.ingest_traces.call_args[0][0]
    assert len(payload.traces) == 1


@mark.asyncio
async def test_token_details_extraction() -> None:
    """Test that reasoning tokens, cached tokens, and other token details are extracted properly."""

    # Test _parse_usage with detailed token information
    usage_with_details = {
        "input_tokens": 100,
        "output_tokens": 50,
        "total_tokens": 150,
        "input_tokens_details": {"cached_tokens": 20, "audio_tokens": 5},
        "output_tokens_details": {"reasoning_tokens": 15, "audio_tokens": 3},
    }

    parsed_usage = _parse_usage(usage_with_details)
    assert parsed_usage["input_tokens"] == 100
    assert parsed_usage["output_tokens"] == 50
    assert parsed_usage["total_tokens"] == 150
    assert parsed_usage["input_tokens_details"] == {"cached_tokens": 20, "audio_tokens": 5}
    assert parsed_usage["output_tokens_details"] == {"reasoning_tokens": 15, "audio_tokens": 3}

    # Test with object that has model_dump
    class MockUsageObject:
        def __init__(self):
            self.input_tokens = 100
            self.output_tokens = 50
            self.total_tokens = 150
            self.input_tokens_details = MockInputTokensDetails()
            self.output_tokens_details = MockOutputTokensDetails()

        def model_dump(self):
            return {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "total_tokens": self.total_tokens,
                "input_tokens_details": self.input_tokens_details,
                "output_tokens_details": self.output_tokens_details,
            }

    class MockInputTokensDetails:
        def __init__(self):
            self.cached_tokens = 30
            self.audio_tokens = 0

        def model_dump(self):
            return {"cached_tokens": self.cached_tokens, "audio_tokens": self.audio_tokens}

    class MockOutputTokensDetails:
        def __init__(self):
            self.reasoning_tokens = 25
            self.audio_tokens = 0

        def model_dump(self):
            return {"reasoning_tokens": self.reasoning_tokens, "audio_tokens": self.audio_tokens}

    mock_usage_obj = MockUsageObject()
    parsed_usage_obj = _parse_usage(mock_usage_obj)
    assert parsed_usage_obj["input_tokens"] == 100
    assert parsed_usage_obj["output_tokens"] == 50
    assert parsed_usage_obj["total_tokens"] == 150
    assert parsed_usage_obj["input_tokens_details"]["cached_tokens"] == 30
    assert parsed_usage_obj["output_tokens_details"]["reasoning_tokens"] == 25

    # Test _extract_llm_data with ResponseSpanData
    mock_response = MagicMock()
    mock_response.output = "Test output"
    mock_response.model = "gpt-4"
    mock_response.temperature = 0.7
    mock_response.usage = mock_usage_obj
    mock_response.error = None
    mock_response.instructions = None
    mock_response.model_dump.return_value = {"model": "gpt-4", "temperature": 0.7, "max_output_tokens": 1000}

    mock_span_data = MagicMock(spec=ResponseSpanData)
    mock_span_data.input = "Test input"
    mock_span_data.response = mock_response

    extracted_data = _extract_llm_data(mock_span_data)

    # Verify standard token counts
    assert extracted_data["num_input_tokens"] == 100
    assert extracted_data["num_output_tokens"] == 50
    assert extracted_data["num_total_tokens"] == 150
    assert extracted_data["num_cached_input_tokens"] == 30
    assert extracted_data["num_reasoning_tokens"] == 25

    # Test with None usage (should not crash)
    mock_span_data_no_usage = MagicMock(spec=ResponseSpanData)
    mock_span_data_no_usage.input = "Test input"
    mock_response_no_usage = MagicMock()
    mock_response_no_usage.output = "Test output"
    mock_response_no_usage.model = "gpt-4"
    mock_response_no_usage.temperature = 0.7
    mock_response_no_usage.usage = None
    mock_response_no_usage.error = None
    mock_response_no_usage.instructions = None
    mock_response_no_usage.model_dump.return_value = {"model": "gpt-4", "temperature": 0.7}
    mock_span_data_no_usage.response = mock_response_no_usage

    extracted_data_no_usage = _extract_llm_data(mock_span_data_no_usage)
    assert extracted_data_no_usage.get("num_input_tokens") is None
    assert extracted_data_no_usage.get("num_output_tokens") is None
    assert extracted_data_no_usage.get("num_total_tokens") is None
    assert "input_tokens_details" not in extracted_data_no_usage["metadata"]
    assert "output_tokens_details" not in extracted_data_no_usage["metadata"]


def test_generation_span_exports_when_input_is_populated_after_start() -> None:
    # Given: a generation span starts without input, as OpenAIChatCompletionsModel does
    # When: OpenAI populates input, output, and usage after the start callback
    # Then: the completed LLM span is exported with its messages and token counts
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Delayed generation input") as openai_trace:
            with agent_span("Agent", parent=openai_trace) as root_span:
                with generation_span(model="gpt-4", parent=root_span) as span:
                    span.span_data.input = [{"role": "user", "content": "Hi"}]
                    span.span_data.output = [{"role": "assistant", "content": "Hello"}]
                    span.span_data.usage = {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3}

        operations = [(s.attributes or {}).get("gen_ai.operation.name") for s in sink.spans]
        assert "chat" in operations, f"Missing LLM span; exported operations: {operations}"
        llm_span = next(s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "chat")
        attributes = llm_span.attributes or {}
        input_messages = json.loads(attributes.get("gen_ai.input.messages", "[]"))
        output_messages = json.loads(attributes.get("gen_ai.output.messages", "[]"))
        assert input_messages[0]["role"] == "user"
        assert "Hi" in str(input_messages[0])
        assert output_messages[0]["role"] == "assistant"
        assert "Hello" in str(output_messages[0])
        assert attributes["gen_ai.usage.input_tokens"] == 1
        assert attributes["gen_ai.usage.output_tokens"] == 2
        assert processor._trace_states == {}
    finally:
        set_trace_processors([])
        logger.terminate()


def test_generation_span_exports_tuple_output() -> None:
    # Given: GenerationSpanData permits a Sequence of output mappings, including a tuple
    # When: a generation span finishes with a tuple containing an assistant message
    # Then: the completed LLM span is exported instead of being discarded during validation
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Tuple generation output") as openai_trace:
            with agent_span("Agent", parent=openai_trace) as root_span:
                with generation_span(
                    input=[{"role": "user", "content": "Hi"}], model="gpt-4", parent=root_span
                ) as span:
                    span.span_data.output = ({"role": "assistant", "content": "Hello"},)

        operations = [(s.attributes or {}).get("gen_ai.operation.name") for s in sink.spans]
        assert "chat" in operations, f"Missing LLM span; exported operations: {operations}"
        llm_span = next(s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "chat")
        output_messages = json.loads((llm_span.attributes or {}).get("gen_ai.output.messages", "[]"))
        assert output_messages[0]["role"] == "assistant"
        assert "Hello" in str(output_messages[0])
        assert processor._trace_states == {}
    finally:
        set_trace_processors([])
        logger.terminate()


def test_workflow_input_falls_back_when_generation_input_is_set_after_start() -> None:
    # Given: a generation span opened without input, then given it inside the span, as OpenAIChatCompletionsModel does
    # When: the trace completes
    # Then: the agent workflow span, which has no input of its own, shows the user message from that LLM call
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    processor = SplunkAOTracingProcessor(splunk_ao_logger=logger, flush_on_trace_end=False)
    set_trace_processors([processor])
    try:
        with agents_tracing.trace("Delayed generation input") as openai_trace:
            with agent_span("Agent", parent=openai_trace) as root_span:
                with generation_span(model="gpt-4", parent=root_span) as gen:
                    # Mirror OpenAIChatCompletionsModel: input is assigned after the span starts.
                    gen.span_data.input = [
                        {"role": "system", "content": "You are a support agent."},
                        {"role": "user", "content": "Look up customer CUST-123"},
                    ]
                    gen.span_data.output = [{"role": "assistant", "content": "Found it."}]

        workflows = [s for s in sink.spans if (s.attributes or {}).get("gen_ai.operation.name") == "invoke_workflow"]
        assert workflows, "Missing workflow span"
        for workflow in workflows:
            input_messages = json.loads((workflow.attributes or {}).get("gen_ai.input.messages", "[]"))
            assert input_messages[0]["role"] == "user"
            assert input_messages[0]["parts"][0]["content"] == "Look up customer CUST-123"
    finally:
        set_trace_processors([])
        logger.terminate()
