from collections.abc import Sequence
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from a2a.client.base_client import BaseClient
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExporter, SpanExportResult

from splunk_ao.deployment import DeploymentMode, StandaloneConfig
from splunk_ao.otel import SplunkAOOTLPExporter, SplunkAOSpanProcessor, add_splunk_ao_span_processor
from splunk_ao_a2a import A2AInstrumentor
from splunk_ao_a2a._constants import INSTRUMENTOR_NAME


class RecordingExporter(SpanExporter):
    def __init__(self) -> None:
        self.spans: list[ReadableSpan] = []

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        pass


@pytest.mark.parametrize("otel_pipeline", [False, True], ids=["direct", "otel-pipeline"])
async def test_a2a_native_span_uses_user_wired_deployment_aware_processor(
    monkeypatch: pytest.MonkeyPatch, otel_pipeline: bool
) -> None:
    delegate = RecordingExporter()
    captured_config: dict[str, object] = {}

    def exporter_factory(**kwargs: object) -> RecordingExporter:
        captured_config.update(kwargs)
        return delegate

    config = MagicMock()
    config.resolve_deployment.return_value = DeploymentMode.STANDALONE
    standalone = StandaloneConfig(
        api_key="standalone-key",
        console_url="https://console.example.com",
        api_url="https://api.example.com",
    )
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", str(otel_pipeline))
    monkeypatch.setenv("SPLUNK_AO_CONSOLE_URL", standalone.console_url)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
    for name in ("SPLUNK_AO_REALM", "SPLUNK_AO_O11Y_TOKEN", "SPLUNK_AO_O11Y_API_TOKEN", "SPLUNK_AO_O11Y_API_URL"):
        monkeypatch.delenv(name, raising=False)
    if otel_pipeline:
        for name in ("SPLUNK_AO_CONSOLE_URL", "SPLUNK_AO_API_KEY", "SPLUNK_AO_API_URL"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("SPLUNK_AO_REALM", "us1")
        monkeypatch.setenv("SPLUNK_AO_O11Y_API_TOKEN", "api-only")

    response = SimpleNamespace()

    async def send_message(*args: object, **kwargs: object):
        yield response

    monkeypatch.setattr(BaseClient, "send_message", send_message)
    with (
        patch("splunk_ao.otel.SplunkAOConfig.get", return_value=config),
        patch("splunk_ao.otel.StandaloneConfig.from_env", return_value=standalone),
    ):
        exporter = SplunkAOOTLPExporter(
            project="a2a-project",
            agentstream="a2a-agent-stream",
            _exporter_factory=exporter_factory,
        )
        processor = SplunkAOSpanProcessor(SpanProcessor=SimpleSpanProcessor, _exporter=exporter)
        provider = TracerProvider()
        assert add_splunk_ao_span_processor(provider, processor) is processor
        instrumentor = A2AInstrumentor()
        instrumentor.instrument(tracer_provider=provider, agent_name="orchestrator")
        try:
            request = SimpleNamespace(context_id="context-id", task_id="task-id")
            assert [event async for event in BaseClient.send_message(object(), request)] == [response]
        finally:
            instrumentor.uninstrument()
            provider.shutdown()

    if otel_pipeline:
        assert captured_config == {}
    else:
        assert captured_config == {
            "endpoint": "https://api.example.com/otel/v1/traces",
            "headers": {
                "Splunk-AO-API-Key": "standalone-key",
                "project": "a2a-project",
                "logstream": "a2a-agent-stream",
            },
        }
    (exported,) = delegate.spans
    assert exported.instrumentation_scope.name == INSTRUMENTOR_NAME
    assert "gen_ai.system" not in exported.attributes
    assert "splunk_ao.system" not in exported.attributes
    assert exported.attributes["a2a.rpc.method"] == "SendMessage"
    assert "splunk_ao.a2a.rpc.method" not in exported.attributes
    assert exported.attributes["gen_ai.conversation.id"] == "context-id"
    assert "splunk_ao.session.id" not in exported.attributes
    assert exported.attributes["gen_ai.operation.name"] == "invoke_agent"
    assert "splunk_ao.operation.name" not in exported.attributes
    assert exported.resource.attributes["splunk_ao.project.name"] == "a2a-project"
    assert exported.resource.attributes["splunk_ao.logstream.name"] == "a2a-agent-stream"
    assert "splunk_ao.project.name" not in exported.attributes
