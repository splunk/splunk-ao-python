import asyncio
import json
import warnings
from collections.abc import Generator
from contextvars import copy_context
from datetime import UTC, datetime
from typing import Literal
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from opentelemetry import context, propagate, trace
from opentelemetry.sdk.trace import ReadableSpan

from galileo_core.helpers.execution import async_run
from splunk_ao import log, splunk_ao_context
from splunk_ao.deployment import DeploymentMode
from splunk_ao.exceptions import SplunkAOLoggerException
from splunk_ao.exporter.span_transform import copy_span_for_export
from splunk_ao.logger import SplunkAOLogger
from splunk_ao.openai import _wrap
from splunk_ao.openai.models import OpenAiModuleDefinition
from splunk_ao.schema.content_blocks import TextContentBlock
from splunk_ao.schema.logged import LoggedTrace
from splunk_ao.schema.trace import TracesIngestRequest
from splunk_ao.shared.exceptions import MissingConfigurationError
from splunk_ao.utils.singleton import SplunkAOLoggerSingleton


class RecordingSink:
    def __init__(self, *, force_flush_result: bool = True, force_flush_error: Exception | None = None) -> None:
        self.spans: list[ReadableSpan] = []
        self.force_flush_result = force_flush_result
        self.force_flush_error = force_flush_error
        self.force_flush_calls = 0
        self.shutdown_calls = 0

    def emit(self, span: ReadableSpan) -> None:
        self.spans.append(span)

    def force_flush(self) -> bool:
        self.force_flush_calls += 1
        if self.force_flush_error is not None:
            raise self.force_flush_error
        return self.force_flush_result

    def shutdown(self) -> None:
        self.shutdown_calls += 1


@pytest.fixture
def recording_sink() -> RecordingSink:
    return RecordingSink()


@pytest.fixture
def otlp_logger(recording_sink: RecordingSink) -> Generator[SplunkAOLogger, None, None]:
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=recording_sink)
    yield logger
    logger.terminate()


def operation_names(spans: list[ReadableSpan]) -> list[str | None]:
    return [(span.attributes or {}).get("gen_ai.operation.name") for span in spans]


def configure_o11y(monkeypatch: pytest.MonkeyPatch, *, ingest_token: bool = True) -> None:
    for name in ("SPLUNK_AO_API_KEY", "SPLUNK_AO_CONSOLE_URL", "SPLUNK_AO_API_URL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SPLUNK_AO_REALM", "us1")
    monkeypatch.setenv("SPLUNK_AO_O11Y_API_TOKEN", "api-token")
    if ingest_token:
        monkeypatch.setenv("SPLUNK_AO_O11Y_TOKEN", "ingest-token")
    else:
        monkeypatch.delenv("SPLUNK_AO_O11Y_TOKEN", raising=False)


def trace_attributes(span: ReadableSpan) -> dict:
    return {key: value for key, value in span.attributes.items() if key.startswith("splunk_ao.trace.")}


def test_frozen_trace_declaration_is_exported_on_parentless_siblings(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    # Given: an explicit trace declaration, separate from each operation's input
    metadata = {"count": 3, "enabled": True, "missing": None}
    tags = ["initial"]
    dataset_metadata = {"row": 1}
    envelope = otlp_logger.start_trace(
        name="support",
        metadata=metadata,
        tags=tags,
        dataset_input="question",
        dataset_output="reference",
        dataset_metadata=dataset_metadata,
    )
    metadata["count"] = 9
    tags.append("later")
    dataset_metadata["row"] = 2
    ids = otlp_logger._otel_ids[envelope.id]
    envelope.input = "changed envelope"
    envelope.name = "changed name"

    # When: direct siblings finish, including an enclosing operation with a child
    otlp_logger.add_llm_span(input="actual prompt", output="answer", model="model")
    otlp_logger.flush()
    assert len(recording_sink.spans) == 1
    otlp_logger.add_workflow_span(input="actual workflow input", name="workflow")
    otlp_logger.add_llm_span(input="nested prompt", output="answer", model="model")
    otlp_logger.conclude(output="done")
    otlp_logger.conclude()

    # Then: both parentless siblings carry the same snapshot.
    first, nested, workflow = recording_sink.spans
    expected = {
        "splunk_ao.trace.schema_version": 1,
        "splunk_ao.trace.name": "support",
        "splunk_ao.trace.metadata": json.dumps({"count": "3", "enabled": "True", "missing": "None"}),
        "splunk_ao.trace.tags": ("initial",),
        "splunk_ao.trace.dataset.input": "question",
        "splunk_ao.trace.dataset.output": "reference",
        "splunk_ao.trace.dataset.metadata": json.dumps({"row": "1"}),
    }
    assert trace_attributes(first) == expected
    assert trace_attributes(workflow) == expected
    for operation in recording_sink.spans:
        assert operation.attributes["splunk_ao.dataset.input"] == "question"
        assert operation.attributes["splunk_ao.dataset.output"] == "reference"
        assert json.loads(operation.attributes["splunk_ao.dataset.metadata"]) == {"row": "1"}
    assert ids.trace_attributes == ()
    assert trace_attributes(nested) == {}
    assert json.loads(first.attributes["gen_ai.input.messages"])[0]["parts"][0]["content"] == "actual prompt"
    assert workflow.name == "invoke_workflow workflow"
    assert workflow.attributes["splunk_ao.span.name"] == "workflow"
    assert first.parent is workflow.parent is None
    assert first.context.trace_id == workflow.context.trace_id
    assert nested.parent == workflow.context


@pytest.mark.parametrize("span_type", ["workflow", "agent"])
@pytest.mark.parametrize("output,redacted_output", [("answer", "safe"), ("", ""), (None, "safe"), ("answer", None)])
def test_conclude_keeps_explicit_outputs_on_the_finishing_operation(
    otlp_logger: SplunkAOLogger,
    recording_sink: RecordingSink,
    span_type: str,
    output: str | None,
    redacted_output: str | None,
) -> None:
    # Given: a declared trace with an earlier completed sibling and an active operation
    envelope = otlp_logger.start_trace()
    otlp_logger.add_llm_span(input="earlier", output="earlier answer", model="model")
    add_span = otlp_logger.add_agent_span if span_type == "agent" else otlp_logger.add_workflow_span
    add_span(input="operation input", name="operation")
    snapshot = otlp_logger._otel_ids[envelope.id].trace_attributes

    # When: the active operation concludes with explicit outputs, followed by another sibling
    otlp_logger.conclude(output=output, redacted_output=redacted_output)
    otlp_logger.add_llm_span(input="later", output="later answer", model="model")
    with pytest.warns(DeprecationWarning, match=r"conclude\(\).*(output|redacted_output) is deprecated") as warnings:
        otlp_logger.conclude(output="envelope only", redacted_output="envelope redacted")
    assert len(warnings) == 2
    assert all(warning.filename == __file__ for warning in warnings)

    # Then: every parentless operation carries the declaration and keeps its own I/O.
    earlier, operation, later = recording_sink.spans
    assert trace_attributes(earlier) == dict(snapshot)
    assert trace_attributes(operation) == trace_attributes(later) == dict(snapshot)
    assert json.loads(operation.attributes["gen_ai.input.messages"])[0]["parts"][0]["content"] == "operation input"
    if output is not None:
        assert json.loads(operation.attributes["gen_ai.output.messages"])[0]["parts"][0]["content"] == output


@pytest.mark.parametrize("declared", [False, True])
def test_conclude_does_not_promote_nested_or_unmarked_operation_outputs(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, declared: bool
) -> None:
    # Given: either a declared or an integration-owned envelope with nested operations
    start_trace = otlp_logger.start_trace if declared else otlp_logger._start_trace_envelope
    start_trace(input="trace input")
    otlp_logger.add_workflow_span(input="outer")
    otlp_logger.add_agent_span(input="inner")
    # When: a nested operation ends, followed by a parent without explicit output
    otlp_logger.conclude(output="nested result", redacted_output="nested redacted")
    otlp_logger.conclude()
    otlp_logger.conclude()
    # Then: child output fallback never becomes an explicit trace-output declaration
    assert len(recording_sink.spans) == 2
    for span in recording_sink.spans:
        assert "splunk_ao.trace.output" not in span.attributes
        assert "splunk_ao.trace.redacted_output" not in span.attributes


@pytest.mark.parametrize("explicit_empty", [False, True])
def test_trace_declaration_preserves_presence(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, explicit_empty: bool
) -> None:
    # Given/When: omitted fields or explicitly empty values
    kwargs = dict(name="", metadata={}, tags=[], dataset_input="", dataset_output="", dataset_metadata={})
    otlp_logger.start_trace(**(kwargs if explicit_empty else {}))
    otlp_logger.add_llm_span(input="prompt", output="answer", model="model")
    attributes = trace_attributes(recording_sink.spans[0])

    # Then: model defaults never manufacture declared fields
    assert attributes.pop("splunk_ao.trace.schema_version") == 1
    assert attributes == (
        {
            "splunk_ao.trace.name": "",
            "splunk_ao.trace.metadata": "{}",
            "splunk_ao.trace.tags": (),
            "splunk_ao.trace.dataset.input": "",
            "splunk_ao.trace.dataset.output": "",
            "splunk_ao.trace.dataset.metadata": "{}",
        }
        if explicit_empty
        else {}
    )


def test_active_trace_redeclaration_does_not_mutate_state(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    # Given: an active declaration
    envelope = otlp_logger.start_trace(name="original")
    identity = dict(otlp_logger._otel_ids)
    # When: a second declaration is attempted
    with patch.object(otlp_logger._logger, "warning") as warning:
        assert otlp_logger.start_trace(name="replacement") is None
    # Then: original lifecycle and declaration remain intact
    assert otlp_logger.current_parent() is envelope
    assert otlp_logger._otel_ids == identity
    warning.assert_called_once_with("Trace fields have already been declared in this execution context.")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="model")
    assert recording_sink.spans[0].attributes["splunk_ao.trace.name"] == "original"


@pytest.mark.parametrize("sampled", [False, True])
@pytest.mark.parametrize("declaration", [{}, {"name": "ignored"}, {"tags": []}])
def test_start_trace_does_not_declare_on_gateway_trace(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, sampled: bool, declaration: dict
) -> None:
    upstream = trace.SpanContext(0x12345, 0x6789, True, trace.TraceFlags(int(sampled)), trace.TraceState())
    token = context.attach(trace.set_span_in_context(trace.NonRecordingSpan(upstream)))
    try:
        with patch.object(otlp_logger._logger, "warning") as warning:
            assert otlp_logger.start_trace(**declaration) is not None
        if declaration:
            warning.assert_called_once_with(
                "start_trace() declaration skipped because this logger has no open root span."
            )
        else:
            warning.assert_not_called()
        otlp_logger.add_llm_span(input="continued", output="answer", model="model")
        otlp_logger.conclude()
        assert otlp_logger.current_parent() is None
        assert trace.get_current_span().get_span_context() == upstream
        assert len(recording_sink.spans) == (1 if sampled else 0)
        if sampled:
            assert all(span.context.trace_id == upstream.trace_id for span in recording_sink.spans)
            assert all(span.parent == upstream for span in recording_sink.spans)
            assert trace_attributes(recording_sink.spans[-1]) == {}
    finally:
        context.detach(token)


def test_start_trace_does_not_declare_on_another_loggers_root(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    otlp_logger._start_trace_envelope()
    root = otlp_logger.add_workflow_span(input="root")
    upstream = trace.get_current_span().get_span_context()
    other = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=recording_sink)
    try:
        assert other.start_trace(name="ignored") is not None
        other.add_llm_span(input="child", output="answer", model="model")
        other.conclude()
        assert trace.get_current_span().get_span_context() == upstream
        assert otlp_logger.current_parent() is root
        otlp_logger.conclude()
        otlp_logger.conclude()

        child, root_span = recording_sink.spans
        assert child.parent == root_span.context
        assert trace_attributes(child) == trace_attributes(root_span) == {}
    finally:
        other.terminate()


def test_deprecated_start_trace_arguments_are_ignored(otlp_logger: SplunkAOLogger) -> None:
    # Given/When: deprecated envelope identity and timing arguments
    old_time = datetime(2000, 1, 1, tzinfo=UTC)
    with pytest.warns(DeprecationWarning) as warnings:
        envelope = otlp_logger.start_trace(created_at=old_time, duration_ns=42, external_id="business-id")
    # Then: no user-supplied timing or external identity enters the envelope
    assert len(warnings) == 3
    assert envelope.created_at != old_time
    assert envelope.metrics.duration_ns is None
    assert envelope.external_id != "business-id"
    assert "_trace_attributes" not in envelope.model_dump()


def test_deprecated_trace_input_is_accepted_without_exporting_it(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    with pytest.warns(DeprecationWarning, match=r"start_trace\(\).*(input|redacted_input) is deprecated") as warnings:
        otlp_logger.start_trace(input=[TextContentBlock(text="trace input")], redacted_input="safe trace input")
    assert len(warnings) == 2
    otlp_logger.add_llm_span(input="actual", output="answer", model="model")

    [span] = recording_sink.spans
    assert trace_attributes(span) == {"splunk_ao.trace.schema_version": 1}
    assert json.loads(span.attributes["gen_ai.input.messages"])[0]["parts"][0]["content"] == "actual"


def test_hook_keeps_explicit_envelope_io() -> None:
    captured = []
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", ingestion_hook=captured.append)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            envelope = logger.start_trace(input="trace input", redacted_input="safe input")
            logger.add_llm_span(input="actual", output="answer", model="model")
            logger.conclude(output="trace output", redacted_output="safe output")
            logger.flush()

        assert captured
        assert (envelope.input, envelope.redacted_input) == ("trace input", "safe input")
        assert (envelope.output, envelope.redacted_output) == ("trace output", "safe output")
    finally:
        logger.terminate()


def test_independent_traces_and_execution_contexts_do_not_share_declarations(recording_sink: RecordingSink) -> None:
    # Given: two execution contexts copied before either originates a declaration
    first_context, second_context = copy_context(), copy_context()

    def operation(name: str) -> int:
        logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=recording_sink)
        try:
            logger.start_trace(input=name, name=name)
            logger.add_llm_span(input="actual", output="answer", model="model")
            logger.conclude()
            return recording_sink.spans[-1].context.trace_id
        finally:
            logger.terminate()

    # When: independent calls run in those contexts, and again without an upstream parent
    first_id = first_context.run(operation, "first")
    second_id = second_context.run(operation, "second")
    third_id = first_context.run(operation, "third")
    # Then: identities and declarations remain independent
    assert len({first_id, second_id, third_id}) == 3
    assert [span.attributes["splunk_ao.trace.name"] for span in recording_sink.spans] == ["first", "second", "third"]


@pytest.mark.parametrize("span_type", ["workflow", "agent"])
def test_decorator_and_manual_calls_keep_upstream_parent(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, span_type: str
) -> None:
    # Given: independent decorator calls within one upstream request
    upstream = trace.SpanContext(0x2468, 0x1357, True, trace.TraceFlags(1), trace.TraceState())
    token = context.attach(trace.set_span_in_context(trace.NonRecordingSpan(upstream)))

    @log(span_type=span_type, params={"metadata": lambda _: {"source": "decorator"}, "tags": lambda _: ["operation"]})
    def operation() -> str:
        return "answer"

    try:
        with patch.object(splunk_ao_context, "get_logger_instance", return_value=otlp_logger):
            # When: a manual declaration runs between two automatic calls under the same trace
            operation()
            assert otlp_logger.start_trace(name="ignored") is not None
            otlp_logger.add_llm_span(input="actual", output="answer", model="model")
            otlp_logger.conclude()
            operation()
        first, manual, continuation = recording_sink.spans
        assert trace_attributes(first) == trace_attributes(manual) == trace_attributes(continuation) == {}
        for span in (first, continuation):
            assert json.loads(span.attributes["splunk_ao.metadata"])["source"] == "decorator"
            assert span.attributes["splunk_ao.tags"] == ("operation",)
        assert first.parent == manual.parent == continuation.parent == upstream
    finally:
        context.detach(token)


def test_declaration_inside_nested_decorator_uses_open_root_operation(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    @log(span_type="workflow", params={"metadata": lambda _: {"scope": "operation"}})
    def operation() -> str:
        root = otlp_logger.current_parent()
        otlp_logger.add_agent_span(input="nested", name="inner")
        nested = otlp_logger.current_parent()
        active_context = trace.get_current_span().get_span_context()
        dataset_metadata = {"row": 1}

        opened = otlp_logger.start_trace(
            name="declared",
            metadata={"scope": "trace"},
            tags=["trace-tag"],
            dataset_input="reference",
            dataset_output="expected",
            dataset_metadata=dataset_metadata,
        )
        dataset_metadata["row"] = 2
        assert opened is None
        assert otlp_logger.current_parent() is nested
        assert trace.get_current_span().get_span_context() == active_context
        assert len(otlp_logger.traces) == 1
        assert otlp_logger.conclude() is root
        return "answer"

    with patch.object(splunk_ao_context, "get_logger_instance", return_value=otlp_logger):
        assert operation() == "answer"

    nested, root = recording_sink.spans
    assert nested.parent == root.context
    assert root.parent is None
    assert trace_attributes(nested) == {}
    assert trace_attributes(root) == {
        "splunk_ao.trace.schema_version": 1,
        "splunk_ao.trace.name": "declared",
        "splunk_ao.trace.metadata": '{"scope": "trace"}',
        "splunk_ao.trace.tags": ("trace-tag",),
        "splunk_ao.trace.dataset.input": "reference",
        "splunk_ao.trace.dataset.output": "expected",
        "splunk_ao.trace.dataset.metadata": '{"row": "1"}',
    }
    assert json.loads(root.attributes["splunk_ao.metadata"])["scope"] == "operation"
    assert otlp_logger.current_parent() is None


@pytest.mark.parametrize("pending_first", [False, True])
def test_start_trace_is_noop_after_any_root_operation_exports(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, pending_first: bool
) -> None:
    envelope = otlp_logger._start_trace_envelope()
    if pending_first:
        otlp_logger.add_tool_span(input="query", output="result", name="pending")
    otlp_logger.add_llm_span(input="earlier", output="earlier answer", model="model")
    with patch.object(otlp_logger._logger, "warning") as warning:
        assert otlp_logger.start_trace(name="too late") is None
    assert otlp_logger.current_parent() is envelope
    warning.assert_called_once_with("start_trace() declaration skipped because a root operation has already exported.")

    otlp_logger.add_llm_span(input="actual", output="answer", model="model")
    otlp_logger.conclude()
    assert len(recording_sink.spans) == (3 if pending_first else 2)
    assert all(trace_attributes(span) == {} and span.parent is None for span in recording_sink.spans)
    assert len({span.context.trace_id for span in recording_sink.spans}) == 1


def test_internal_envelope_preserves_timing_without_declaration(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    # Given/When: integration bookkeeping supplies an internal timestamp
    created_at = datetime(2000, 1, 1, tzinfo=UTC)
    envelope = otlp_logger._start_trace_envelope(input="automatic", created_at=created_at, duration_ns=42)
    otlp_logger.add_llm_span(input="actual", output="answer", model="model")
    # Then: private timing remains supported without originating trace fields
    assert envelope.created_at == created_at
    assert envelope.metrics.duration_ns == 42
    assert trace_attributes(recording_sink.spans[0]) == {}


def test_hook_payload_excludes_private_declaration_and_preserves_dispatch() -> None:
    # Given: legacy hook egress, with the same supplied manual fields
    hook = Mock()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", ingestion_hook=hook)
    try:
        envelope = logger.start_trace(input="question", name="support", metadata={"count": 3})
        logger.add_llm_span(input="prompt", output="answer", model="model")
        logger.conclude(output="done")
        # When: completed legacy payloads are dispatched
        logger.flush()
        # Then: normal envelope fields remain, with no wire snapshot leaking into models
        hook.assert_called_once()
        assert envelope.input == "question"
        assert envelope.user_metadata == {"count": "3"}
        assert "_trace_attributes" not in envelope.model_dump()
        assert "splunk_ao.trace." not in json.dumps(envelope.model_dump(mode="json"))
    finally:
        logger.terminate()


def test_complete_leaf_is_enqueued_before_flush(otlp_logger: SplunkAOLogger, recording_sink: RecordingSink) -> None:
    root = otlp_logger.start_trace(input="question")
    envelope_context = otlp_logger._otel_ids[root.id].span_context
    leaf = otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    assert operation_names(recording_sink.spans) == ["chat"]
    assert recording_sink.spans[0].parent is None
    assert recording_sink.spans[0].context != envelope_context
    assert leaf.id not in otlp_logger._otel_ids
    assert root.id in otlp_logger._otel_ids
    assert recording_sink.force_flush_calls == 0


def test_path1_session_is_captured_when_stable_span_identity_is_assigned(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    otlp_logger.set_session("conversation-at-start")
    otlp_logger.start_trace(input="question")
    otlp_logger.add_workflow_span(input="work", name="workflow")

    otlp_logger.set_session("conversation-changed-later")
    otlp_logger.conclude(output="done")
    otlp_logger.conclude(output="trace done")

    [workflow_span] = recording_sink.spans
    assert workflow_span.attributes["gen_ai.conversation.id"] == "conversation-at-start"
    assert "splunk_ao.session.id" not in workflow_span.attributes
    otlp_logger.clear_session()


def test_single_llm_trace_emits_only_real_child(otlp_logger: SplunkAOLogger, recording_sink: RecordingSink) -> None:
    otlp_logger.add_single_llm_span_trace(input="question", output="answer", model="gpt-5")

    [llm_span] = recording_sink.spans
    assert operation_names(recording_sink.spans) == ["chat"]
    assert "splunk_ao.span.name" not in llm_span.attributes
    assert llm_span.context is not None
    assert llm_span.parent is None
    assert otlp_logger._otel_ids == {}
    assert otlp_logger.traces == []


def test_explicit_llm_name_keeps_the_genai_span_name(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    otlp_logger.start_trace(input="question")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5", name="Answer customer")

    [span] = recording_sink.spans
    exported = copy_span_for_export(span)
    assert exported.name == "chat gpt-5"
    assert exported.attributes["splunk_ao.span.name"] == "Answer customer"


@pytest.mark.parametrize("method", ["add_agent_span", "add_tool_span", "add_retriever_span", "add_control_span"])
@pytest.mark.parametrize("name", [None, "Answer customer"])
def test_logger_exports_only_a_supplied_display_name(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, method: str, name: str | None
) -> None:
    otlp_logger.start_trace(input="question")
    kwargs = {"output": "answer"} if method == "add_retriever_span" else {}
    if name is not None:
        kwargs["name"] = name
    getattr(otlp_logger, method)(input="prompt", **kwargs)
    otlp_logger.conclude(conclude_all=True)

    [span] = recording_sink.spans
    assert span.attributes.get("splunk_ao.span.name") == name


@pytest.mark.asyncio
@pytest.mark.parametrize("span_type", ["workflow", "tool", "retriever", "llm", "agent"])
@pytest.mark.parametrize("decorator_name", [None, "Answer customer"])
async def test_decorator_exports_only_a_supplied_display_name(
    otlp_logger: SplunkAOLogger,
    recording_sink: RecordingSink,
    decorator_name: str | None,
    span_type: Literal["workflow", "tool", "retriever", "llm", "agent"],
) -> None:
    @log(name=decorator_name, span_type=span_type)
    def answer() -> str:
        return "answer"

    @log(name=decorator_name, span_type=span_type)
    async def async_answer() -> str:
        return "answer"

    with patch.object(splunk_ao_context, "get_logger_instance", return_value=otlp_logger):
        assert answer() == "answer"
        assert await async_answer() == "answer"

    sync_span, async_span = recording_sink.spans
    assert sync_span.attributes.get("splunk_ao.span.name") == decorator_name
    assert async_span.attributes.get("splunk_ao.span.name") == decorator_name
    if span_type == "workflow":
        assert sync_span.name == f"invoke_workflow {decorator_name or 'answer'}"
        assert async_span.name == f"invoke_workflow {decorator_name or 'async_answer'}"


def test_decorator_does_not_export_a_default_function_argument_as_a_display_name(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    @log(span_type="workflow")
    def answer(name: str = "default name") -> str:
        return name

    with patch.object(splunk_ao_context, "get_logger_instance", return_value=otlp_logger):
        answer()
        answer("caller name")

    default_span, caller_span = recording_sink.spans
    assert default_span.name == "invoke_workflow default name"
    assert "splunk_ao.span.name" not in default_span.attributes
    assert caller_span.attributes["splunk_ao.span.name"] == "caller name"


@pytest.mark.parametrize("nested", [False, True])
def test_agent_inherits_last_llm_output_and_finish_reason(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, nested: bool
) -> None:
    # Given: a manual agent with a completed LLM child
    otlp_logger.start_trace(input="question")
    otlp_logger.add_agent_span(input="question", name="agent")
    if nested:
        otlp_logger.add_workflow_span(input="question", name="nested")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5", finish_reason="stop")

    # When: parents conclude without explicit outputs
    otlp_logger.conclude(conclude_all=True)

    # Then: both the LLM and enclosing operations preserve the answer and its reason
    for span in recording_sink.spans:
        output = json.loads(span.attributes["gen_ai.output.messages"])
        assert output[0]["parts"] == [{"type": "text", "content": "answer"}]
        assert output[0]["finish_reason"] == "stop"
        assert "splunk_ao.trace.output" not in span.attributes
    assert recording_sink.spans[0].attributes["gen_ai.response.finish_reasons"] == ("stop",)


@pytest.mark.parametrize("output", ["", "Different answer"])
def test_agent_explicit_output_does_not_inherit_child_finish_reason(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, output: str
) -> None:
    # Given: an LLM answer with a known finish reason
    otlp_logger.start_trace(input="question")
    otlp_logger.add_agent_span(input="question", name="agent")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5", finish_reason="stop")

    # When: the agent concludes with a different explicit output
    otlp_logger.conclude(output=output)
    otlp_logger.conclude()

    # Then: the output is preserved and the child's reason is not assigned to it
    agent_output = json.loads(recording_sink.spans[-1].attributes["gen_ai.output.messages"])
    assert agent_output[0]["parts"] == [{"type": "text", "content": output}]
    assert agent_output[0]["finish_reason"] == "unknown"


def test_single_llm_trace_preserves_finish_reason(otlp_logger: SplunkAOLogger, recording_sink: RecordingSink) -> None:
    # Given/When: a single completed LLM trace with a provider finish reason
    otlp_logger.add_single_llm_span_trace(input="question", output="answer", model="gpt-5", finish_reason="length")

    # Then: the provider's reason is present in the exported message and attribute
    [span] = recording_sink.spans
    assert span.attributes["gen_ai.response.finish_reasons"] == ("length",)
    assert json.loads(span.attributes["gen_ai.output.messages"])[0]["finish_reason"] == "length"


@pytest.mark.parametrize("return_answer", [False, True])
def test_openai_answer_and_finish_reason_reach_decorated_agent(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, create_chat_completion, return_answer: bool
) -> None:
    # Given: an instrumented OpenAI completion with a provider finish reason
    definition = OpenAiModuleDefinition(
        module="openai.resources.chat.completions", object="Completions", method="create", type="chat", sync=True
    )
    wrapped = _wrap(definition, lambda: otlp_logger)

    @log(span_type="agent")
    def agent() -> str | None:
        response = wrapped(
            Mock(return_value=create_chat_completion),
            None,
            (),
            {"messages": [{"role": "user", "content": "question"}], "model": "gpt-5"},
        )
        answer = response.choices[0].message.content
        print(answer)
        return answer if return_answer else None

    # When: the agent prints the answer, optionally returning it as well
    with patch.object(splunk_ao_context, "get_logger_instance", return_value=otlp_logger):
        assert agent() == (create_chat_completion.choices[0].message.content if return_answer else None)

    # Then: the parent and child have identical output and the provider's finish reason
    llm, parent = recording_sink.spans
    assert parent.attributes["gen_ai.output.messages"] == llm.attributes["gen_ai.output.messages"]
    assert json.loads(parent.attributes["gen_ai.output.messages"])[0]["finish_reason"] == "stop"


def test_llm_span_per_modality_tokens_reach_exported_attributes(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    # Given: an LLM span logged with an image/audio breakdown of its token counts
    otlp_logger.start_trace(input="question")
    otlp_logger.add_llm_span(
        input="prompt",
        output="answer",
        model="gemini-2.5-flash",
        num_input_tokens=120,
        num_output_tokens=40,
        image_input_tokens=5,
        audio_input_tokens=100,
        audio_output_tokens=20,
        image_output_tokens=0,
    )

    # When: the completed span is copied for export
    exported = copy_span_for_export(recording_sink.spans[0])

    # Then: every modality count is on the wire under its token-details attribute
    attributes = exported.attributes or {}
    assert attributes["gen_ai.usage.image.input_tokens"] == 5
    assert attributes["gen_ai.usage.audio.input_tokens"] == 100
    assert attributes["gen_ai.usage.audio.output_tokens"] == 20
    assert attributes["gen_ai.usage.image.output_tokens"] == 0


@pytest.mark.parametrize("redacted_output", [None, ["[REDACTED]"], []])
def test_retriever_exports_redacted_documents_only_when_supplied(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, redacted_output: list[str] | None
) -> None:
    otlp_logger.start_trace(name="retrieval")
    otlp_logger.add_retriever_span(input="query", output=["document"], redacted_output=redacted_output)
    otlp_logger.conclude()

    (span,) = recording_sink.spans
    attrs = span.attributes or {}
    assert json.loads(attrs["gen_ai.retrieval.documents"]) == [{"content": "document", "metadata": {}}]
    if redacted_output is None:
        assert "splunk_ao.redacted_output" not in attrs
    else:
        assert json.loads(attrs["splunk_ao.redacted_output"]) == [
            {"content": document, "metadata": {}} for document in redacted_output
        ]


@pytest.mark.parametrize(("leaf_kind", "leaf_operation"), [("tool", "execute_tool"), ("retriever", "retrieval")])
def test_pending_leaf_emits_when_trace_envelope_is_released(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, leaf_kind: str, leaf_operation: str
) -> None:
    otlp_logger.start_trace(input="question")
    if leaf_kind == "tool":
        leaf = otlp_logger.add_tool_span(input="args", output="result", name="search")
    else:
        leaf = otlp_logger.add_retriever_span(input="query", output=["document"], name="search")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    assert operation_names(recording_sink.spans) == ["chat"]
    assert leaf.id in otlp_logger._pending_otel_steps

    otlp_logger.conclude(output="answer")

    assert operation_names(recording_sink.spans) == ["chat", leaf_operation]
    llm, sibling = recording_sink.spans
    assert llm.parent is sibling.parent is None
    assert llm.context.trace_id == sibling.context.trace_id
    assert trace_attributes(llm) == trace_attributes(sibling) == {"splunk_ao.trace.schema_version": 1}
    assert otlp_logger._otel_ids == {}


def test_promoted_tool_emits_after_child_and_before_root(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    root = otlp_logger.start_trace(input="question")
    tool = otlp_logger.add_tool_span(input="args", output="result", name="search")
    tool._parent = root
    otlp_logger._set_current_parent(tool)
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    otlp_logger.conclude(output="result")
    otlp_logger.conclude(output="answer")

    llm_span, tool_span = recording_sink.spans
    assert operation_names(recording_sink.spans) == ["chat", "execute_tool"]
    assert llm_span.parent == tool_span.context
    assert tool_span.parent is None


def test_conclude_all_emits_each_open_parent_once(otlp_logger: SplunkAOLogger, recording_sink: RecordingSink) -> None:
    root = otlp_logger.start_trace(input="question")
    envelope_context = otlp_logger._otel_ids[root.id].span_context
    otlp_logger.add_workflow_span(input="workflow")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    with pytest.warns(DeprecationWarning, match=r"conclude\(\) output is deprecated"):
        otlp_logger.conclude(output="done", conclude_all=True)

    llm_span, workflow_span = recording_sink.spans
    assert operation_names(recording_sink.spans) == ["chat", "invoke_workflow"]
    assert llm_span.parent == workflow_span.context
    assert workflow_span.parent is None
    assert all(span.context != envelope_context and span.parent != envelope_context for span in recording_sink.spans)
    assert json.loads(workflow_span.attributes["gen_ai.output.messages"])[0]["parts"][0]["content"] == "done"
    assert "splunk_ao.trace.output" not in workflow_span.attributes
    assert "splunk_ao.trace.output" not in llm_span.attributes
    assert otlp_logger._otel_ids == {}


def test_top_level_span_inherits_external_upstream_parent(recording_sink: RecordingSink) -> None:
    remote_context = propagate.extract({"traceparent": "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"})
    upstream_context = trace.get_current_span(remote_context).get_span_context()
    token = context.attach(remote_context)
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=recording_sink)
    try:
        assert logger.start_trace(name="remote continuation") is not None
        logger.add_llm_span(input="prompt", output="answer", model="gpt-5")
        logger.conclude()

        [llm_span] = recording_sink.spans
        assert llm_span.context is not None
        assert llm_span.context.trace_id == upstream_context.trace_id
        assert llm_span.parent == upstream_context
        assert trace_attributes(llm_span) == {}
        assert trace.get_current_span().get_span_context() == upstream_context
    finally:
        logger.terminate()
        context.detach(token)


def test_export_preserves_non_empty_schema_valid_genai_content(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    otlp_logger.start_trace(input="question")
    otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    source_attributes = recording_sink.spans[0].attributes or {}
    source_output_messages = json.loads(source_attributes["gen_ai.output.messages"])
    expected_output_messages = [
        {"finish_reason": "unknown", "parts": [{"content": "answer", "type": "text"}], "role": "assistant"}
    ]
    assert source_output_messages == expected_output_messages

    exported = copy_span_for_export(recording_sink.spans[0])
    attributes = exported.attributes or {}

    assert json.loads(attributes["gen_ai.output.messages"]) == expected_output_messages
    assert "splunk_ao.output.messages" not in attributes


def test_conversion_failure_releases_leaf_and_restores_parent(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    root = otlp_logger.start_trace(input="question")
    root_ids = otlp_logger._otel_ids[root.id]

    with patch.object(otlp_logger._converter, "convert_span", side_effect=RuntimeError("boom")):
        leaf = otlp_logger.add_llm_span(input="prompt", output="answer", model="gpt-5")

    assert leaf is not None
    assert leaf.id not in otlp_logger._otel_ids
    assert root.id in otlp_logger._otel_ids
    assert trace.get_current_span().get_span_context() == root_ids.span_context
    assert recording_sink.spans == []


def test_flush_only_drains_and_does_not_complete_open_trace(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink
) -> None:
    root = otlp_logger.start_trace(input="unfinished")

    assert otlp_logger.flush() is None

    assert recording_sink.force_flush_calls == 1
    assert recording_sink.spans == []
    assert root.id in otlp_logger._otel_ids
    assert otlp_logger.current_parent() is root


@pytest.mark.asyncio
async def test_async_flush_offloads_force_flush(
    otlp_logger: SplunkAOLogger, recording_sink: RecordingSink, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[object] = []

    async def tracking_to_thread(func):
        calls.append(func)
        return func()

    monkeypatch.setattr(asyncio, "to_thread", tracking_to_thread)

    assert await otlp_logger.async_flush() is None
    assert calls == [recording_sink.force_flush]


def test_flush_does_not_use_session_crud_client(otlp_logger: SplunkAOLogger, recording_sink: RecordingSink) -> None:
    crud_client = otlp_logger._traces_client
    assert crud_client is not None
    crud_client.ingest_traces = Mock()
    crud_client.ingest_spans = Mock()
    crud_client.update_trace = Mock()
    crud_client.update_span = Mock()

    otlp_logger.start_trace(input="question")
    otlp_logger.conclude(output="answer")
    otlp_logger.flush()

    crud_client.ingest_traces.assert_not_called()
    crud_client.ingest_spans.assert_not_called()
    crud_client.update_trace.assert_not_called()
    crud_client.update_span.assert_not_called()
    assert recording_sink.force_flush_calls == 1


def test_terminate_drains_shuts_down_once_and_discards_unfinished_context() -> None:
    sink = RecordingSink()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=sink)
    logger.start_trace(input="unfinished")

    logger.terminate()
    logger.terminate()

    assert sink.spans == []
    assert sink.force_flush_calls == 1
    assert sink.shutdown_calls == 1
    assert logger._otel_ids == {}
    assert logger.current_parent() is None
    assert not trace.get_current_span().get_span_context().is_valid


def test_terminate_still_shuts_down_when_drain_raises() -> None:
    sink = RecordingSink(force_flush_error=RuntimeError("drain failed"))
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=sink)

    logger.terminate()

    assert sink.force_flush_calls == 1
    assert sink.shutdown_calls == 1


def test_logger_does_not_replace_global_tracer_provider(recording_sink: RecordingSink) -> None:
    provider = trace.get_tracer_provider()
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="log-stream-id", _sink=recording_sink)

    assert trace.get_tracer_provider() is provider
    logger.terminate()


def test_o11y_names_build_routing_without_eager_lookup(
    monkeypatch: pytest.MonkeyPatch, recording_sink: RecordingSink
) -> None:
    configure_o11y(monkeypatch)
    monkeypatch.setenv("OTEL_SERVICE_NAME", "travel-planner")

    with (
        patch.object(SplunkAOLogger, "_init_project") as init_project,
        patch.object(SplunkAOLogger, "_init_agent_stream") as init_log_stream,
    ):
        logger = SplunkAOLogger(project="project", agent_stream="stream", _sink=recording_sink)

    assert logger._deployment == DeploymentMode.O11Y
    assert logger._traces_client is None
    assert logger._resource.attributes["service.name"] == "travel-planner"
    assert logger._resource.attributes["splunk_ao.project.name"] == "project"
    assert logger._resource.attributes["splunk_ao.logstream.name"] == "stream"
    init_project.assert_not_called()
    init_log_stream.assert_not_called()
    logger.terminate()


def test_o11y_ids_construct_session_client_without_lookup(
    monkeypatch: pytest.MonkeyPatch, recording_sink: RecordingSink
) -> None:
    configure_o11y(monkeypatch)

    with (
        patch.object(SplunkAOLogger, "_init_project") as init_project,
        patch.object(SplunkAOLogger, "_init_agent_stream") as init_log_stream,
    ):
        logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=recording_sink)

    assert logger._traces_client is not None
    init_project.assert_not_called()
    init_log_stream.assert_not_called()
    logger.terminate()


def test_o11y_name_session_client_is_resolved_lazily(
    monkeypatch: pytest.MonkeyPatch, recording_sink: RecordingSink
) -> None:
    configure_o11y(monkeypatch)
    logger = SplunkAOLogger(project="project", agent_stream="stream", _sink=recording_sink)
    session_client = MagicMock()

    def resolve_project() -> None:
        logger.project_id = "project-id"

    def resolve_log_stream() -> None:
        logger.agent_stream_id = "stream-id"

    with (
        patch.object(logger, "_init_project", side_effect=resolve_project) as init_project,
        patch.object(logger, "_init_agent_stream", side_effect=resolve_log_stream) as init_log_stream,
        patch.object(logger, "_create_traces_client", return_value=session_client),
    ):
        assert logger._ensure_session_crud_client() is session_client
        assert logger._ensure_session_crud_client() is session_client

    init_project.assert_called_once()
    init_log_stream.assert_called_once()
    logger.terminate()


@pytest.mark.parametrize("operation", ["sync_session", "async_session", "async_ingest"])
def test_o11y_lazy_routing_allows_nested_request_on_calling_loop(
    monkeypatch: pytest.MonkeyPatch, recording_sink: RecordingSink, operation: str
) -> None:
    # Given: unresolved routing and a nested request forced onto the calling event loop.
    configure_o11y(monkeypatch)
    logger = SplunkAOLogger(project="project", agent_stream="stream", _sink=recording_sink)
    assert logger._traces_client is None
    session_client = MagicMock()
    session_client.create_session = AsyncMock(return_value={"id": "session-id"})
    session_client.ingest_traces = AsyncMock()
    calling_loop: asyncio.AbstractEventLoop | None = None
    original_start = logger._start_or_get_session_async
    request = TracesIngestRequest(traces=[LoggedTrace(input="question")])

    async def resolve_project_id() -> str:
        return "project-id"

    def resolve_project() -> None:
        assert calling_loop is not None
        pending = asyncio.run_coroutine_threadsafe(resolve_project_id(), calling_loop)
        # A timeout bounds the failure on the old code instead of leaking a deadlocked pool.
        logger.project_id = pending.result(timeout=2)

    def resolve_stream() -> None:
        logger.agent_stream_id = "stream-id"

    async def start_session(**kwargs) -> str:
        nonlocal calling_loop
        calling_loop = asyncio.get_running_loop()
        return await original_start(**kwargs)

    async def ingest() -> None:
        nonlocal calling_loop
        calling_loop = asyncio.get_running_loop()
        await logger.async_ingest_traces(request)

    with (
        patch.object(logger, "_init_project", side_effect=resolve_project) as init_project,
        patch.object(logger, "_init_agent_stream", side_effect=resolve_stream) as init_stream,
        patch("splunk_ao.logger.logger.Traces", return_value=session_client),
        patch.object(logger, "_start_or_get_session_async", side_effect=start_session),
    ):
        try:
            # When: a public API resolves routing, then reuses the cached client.
            for _ in range(2):
                if operation == "sync_session":
                    assert logger.start_session(name="session") == "session-id"
                elif operation == "async_session":
                    assert asyncio.run(logger.async_start_session(name="session")) == "session-id"
                else:
                    # Async ingestion hooks are also invoked on the async_run pool.
                    async_run(ingest())

            # Then: the nested request completed and routing was resolved only once.
            init_project.assert_called_once()
            init_stream.assert_called_once()
            assert logger._traces_client is session_client
            if operation == "async_ingest":
                assert session_client.ingest_traces.await_count == 2
            else:
                assert session_client.create_session.await_count == 2
                assert logger.session_id == "session-id"
        finally:
            logger.terminate()


def test_o11y_no_routing_exports_but_explicit_session_fails(
    monkeypatch: pytest.MonkeyPatch, recording_sink: RecordingSink
) -> None:
    configure_o11y(monkeypatch)
    for name in ("SPLUNK_AO_PROJECT", "SPLUNK_AO_PROJECT_ID", "SPLUNK_AO_LOG_STREAM", "SPLUNK_AO_LOG_STREAM_ID"):
        monkeypatch.delenv(name, raising=False)
    logger = SplunkAOLogger(_sink=recording_sink)

    logger.start_trace(input="question")
    logger.add_llm_span(input="prompt", output="answer", model="gpt-5")
    logger.conclude(output="answer")

    assert len(recording_sink.spans) == 1
    assert recording_sink.spans[0].parent is None
    assert logger._resource.attributes.get("splunk_ao.project.name") is None
    with pytest.raises(SplunkAOLoggerException, match=r"project.*agent stream or experiment"):
        logger.start_session(name="session")
    assert logger._traces_client is None
    logger.terminate()


def test_o11y_crud_only_token_cannot_construct_telemetry_logger(monkeypatch: pytest.MonkeyPatch) -> None:
    configure_o11y(monkeypatch, ingest_token=False)

    with pytest.raises(MissingConfigurationError, match="SPLUNK_AO_O11Y_TOKEN"):
        SplunkAOLogger(project="project", agent_stream="stream")


def test_singleton_keeps_id_routes_distinct_and_resets_one(monkeypatch: pytest.MonkeyPatch) -> None:
    configure_o11y(monkeypatch)
    singleton = SplunkAOLoggerSingleton()
    first = singleton.get(project_id="project-1", agent_stream_id="stream")
    second = singleton.get(project_id="project-2", agent_stream_id="stream")

    assert first is singleton.get(project_id="project-1", agent_stream_id="stream")
    assert first is not second

    singleton.reset(project_id="project-1", agent_stream_id="stream")

    assert first._terminated
    assert not second._terminated
    assert list(singleton.get_all_loggers().values()) == [second]


def test_singleton_reset_matches_ingestion_hook_logger() -> None:
    singleton = SplunkAOLoggerSingleton()
    logger = singleton.get(project="project", agent_stream="stream", ingestion_hook=lambda _: None)

    singleton.reset(project="project", agent_stream="stream")

    assert logger._terminated
    assert singleton.get_all_loggers() == {}
