"""Exercise ADK's real runner and Splunk AO's OTLP HTTP exporter."""

from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest
from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.models import LlmRequest, LlmResponse
from google.adk.models.base_llm import BaseLlm
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.trace.v1.trace_pb2 import Span

from splunk_ao import splunk_ao_context
from splunk_ao.deployment import StandaloneConfig
from splunk_ao.utils.singleton import SplunkAOLoggerSingleton
from splunk_ao_adk import SplunkAOADKPlugin


def get_temperature() -> dict[str, int]:
    """Return the temperature in Celsius."""
    return {"celsius": 22}


class WeatherModel(BaseLlm):
    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncIterator[LlmResponse]:
        if any(part.function_response for content in llm_request.contents for part in content.parts or ()):
            part = types.Part.from_text(text="It is 22°C.")
        else:
            part = types.Part.from_function_call(name="get_temperature", args={})
        yield LlmResponse(
            content=types.Content(role="model", parts=[part]),
            usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=5, candidates_token_count=3),
            finish_reason=types.FinishReason.STOP,
        )


@pytest.fixture
def collector(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[list[tuple[str, dict[str, str], bytes]]]:
    requests: list[tuple[str, dict[str, str], bytes]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, {name.lower(): value for name, value in self.headers.items()}, body))
            self.send_response(200)
            self.send_header("content-type", "application/x-protobuf" if pipeline else "application/json")
            self.end_headers()
            self.wfile.write(response)

    response, pipeline = request.param
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        endpoint = f"http://127.0.0.1:{server.server_port}/otel/v1/traces"
        monkeypatch.setattr(StandaloneConfig, "otlp_endpoint", property(lambda _config: endpoint))
        monkeypatch.setenv("SPLUNK_AO_CONSOLE_URL", "http://fake.test:8088")
        monkeypatch.setenv("SPLUNK_AO_API_KEY", "api-1234567890")
        monkeypatch.setenv("SPLUNK_AO_PROJECT", "test-project")
        monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM", "test-log-stream")
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
        monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", str(pipeline))
        if pipeline:
            monkeypatch.setenv(
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", f"http://127.0.0.1:{server.server_port}/gateway/otlp"
            )
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
            monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "x-gateway-token=local-token")
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("no_proxy", "127.0.0.1")
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield requests
        finally:
            SplunkAOLoggerSingleton().reset_all()
            server.shutdown()
            thread.join()


@pytest.mark.parametrize(
    ("collector", "accepted", "pipeline"),
    [
        ((b'{"valid":1}', False), True, False),
        ((b'{"valid":0,"invalid":{"test-rejection":1}}', False), False, False),
        ((b"", True), True, True),
    ],
    indirect=["collector"],
    ids=["accepted", "rejected", "otel-pipeline"],
)
async def test_adk_runner_exports_agent_model_and_tool_spans(
    collector: list[tuple[str, dict[str, str], bytes]], accepted: bool, pipeline: bool
) -> None:
    # Given: a local model and a real ADK app with the default Splunk AO plugin.
    plugin = SplunkAOADKPlugin()
    agent = LlmAgent(name="weather", model=WeatherModel(model="test-weather"), tools=[get_temperature])
    app = App(name="weather_app", root_agent=agent, plugins=[plugin])
    sessions = InMemorySessionService()
    session = await sessions.create_session(app_name=app.name, user_id="test-user")

    # When: the model calls a tool and completes the turn through ADK's runner.
    async with Runner(app=app, session_service=sessions) as runner:
        events = [
            event
            async for event in runner.run_async(
                user_id=session.user_id,
                session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part.from_text(text="What is the temperature?")]),
            )
        ]
    logger = splunk_ao_context.get_logger_instance()
    await logger.async_flush()

    # Then: the application response and its complete span tree reach their intended destinations.
    assert events[-1].is_final_response()
    assert events[-1].content.parts[0].text == "It is 22°C."
    assert collector
    if not pipeline:
        assert logger.export_health.healthy is accepted
        if not accepted:
            assert logger.export_health.last_failure is not None
            assert logger.export_health.last_failure.category == "rejected"
    spans = []
    for path, headers, body in collector:
        assert headers["content-type"] == "application/x-protobuf"
        if pipeline:
            assert path == "/gateway/otlp"
            assert headers["x-gateway-token"] == "local-token"
            assert "splunk-ao-api-key" not in headers
        else:
            assert path == "/otel/v1/traces"
            assert headers["splunk-ao-api-key"] == "api-1234567890"
            assert headers["project"] == "test-project"
            assert headers["logstream"] == "test-log-stream"
        request = ExportTraceServiceRequest.FromString(body)
        for resource in request.resource_spans:
            attributes = {attribute.key: attribute.value.string_value for attribute in resource.resource.attributes}
            assert attributes["splunk_ao.project.name"] == "test-project"
            assert attributes["splunk_ao.logstream.name"] == "test-log-stream"
            spans.extend(span for scope in resource.scope_spans for span in scope.spans)

    operations: dict[str, list[Span]] = {}
    for span in spans:
        attrs = {attribute.key: attribute.value for attribute in span.attributes}
        operations.setdefault(attrs["gen_ai.operation.name"].string_value, []).append(span)
        assert attrs["gen_ai.conversation.id"].string_value
    assert {operation: len(items) for operation, items in operations.items()} == {
        "invoke_workflow": 1,
        "invoke_agent": 1,
        "chat": 2,
        "execute_tool": 1,
    }
    workflow_span = operations["invoke_workflow"][0]
    agent_span = operations["invoke_agent"][0]
    assert not workflow_span.parent_span_id
    assert agent_span.parent_span_id == workflow_span.span_id
    assert {span.trace_id for span in spans} == {workflow_span.trace_id}
    assert all(span.parent_span_id == agent_span.span_id for span in operations["chat"])
    assert operations["execute_tool"][0].parent_span_id == agent_span.span_id
