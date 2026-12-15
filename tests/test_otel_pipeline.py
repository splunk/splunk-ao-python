from contextvars import ContextVar
from unittest.mock import AsyncMock, Mock

import pytest
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter as GrpcExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter as HttpExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from splunk_ao import LlmSpan, SplunkAOLogger, otel
from splunk_ao.exporter.config import RoutingAttrs
from splunk_ao.exporter.otel_pipeline import build_otel_pipeline_exporter, use_otel_pipeline
from splunk_ao.exporter.sink import build_span_sink
from splunk_ao.logger import logger as logger_module
from splunk_ao.shared.exceptions import ConfigurationError

PROJECT = "84d2ee44-b096-440e-a33b-4156d2b24b65"
STREAM = "56d5d8f7-a035-4019-a400-8048d46c0698"


@pytest.fixture
def pipeline(monkeypatch):
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", "true")
    monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)
    monkeypatch.setattr(logger_module, "build_standalone_exporter", Mock(side_effect=AssertionError))
    monkeypatch.setattr(logger_module, "build_o11y_exporter", Mock(side_effect=AssertionError))
    monkeypatch.setattr(otel, "build_standalone_exporter", Mock(side_effect=AssertionError))
    monkeypatch.setattr(otel, "build_o11y_exporter", Mock(side_effect=AssertionError))


@pytest.mark.parametrize("deployment", ["standalone", "o11y"])
def test_export_via_pipeline_preserves_logger_crud_and_external_spans(pipeline, monkeypatch, deployment):
    if deployment == "o11y":
        monkeypatch.delenv("SPLUNK_AO_API_KEY")
        monkeypatch.delenv("SPLUNK_AO_CONSOLE_URL")
        monkeypatch.setenv("SPLUNK_AO_REALM", "us1")
        monkeypatch.setenv("SPLUNK_AO_O11Y_API_TOKEN", "api-only")
        monkeypatch.delenv("SPLUNK_AO_O11Y_TOKEN", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")

    exported = InMemorySpanExporter()
    factory = Mock(return_value=exported)
    monkeypatch.setattr("splunk_ao.exporter.otel_pipeline.OTLPSpanExporter", factory)
    traces_client = Mock(create_session=AsyncMock(return_value={"id": "fake-session"}))
    create_traces_client = Mock(return_value=traces_client)
    monkeypatch.setattr(SplunkAOLogger, "_create_traces_client", create_traces_client)
    logger = SplunkAOLogger(project_id=PROJECT, agent_stream_id=STREAM)
    provider = TracerProvider()
    try:
        assert logger.start_session("Pipeline session") == "fake-session"
        logger.start_trace(name="Logger workflow")
        logger.add_llm_span(input="Question", output="Answer", model="example-model", duration_ns=123)
        logger.conclude()
        logger.flush()
        create_traces_client.assert_called_once_with()
        traces_client.create_session.assert_awaited_once()
        traces_client.ingest_traces.assert_not_called()

        provider.add_span_processor(otel.SplunkAOSpanProcessor(project_id=PROJECT, agent_stream_id=STREAM))
        with provider.get_tracer(__name__).start_as_current_span("External operation"):
            pass
        assert provider.force_flush()
        spans = exported.get_finished_spans()
        assert len(spans) == 2
        assert spans[0].attributes["gen_ai.request.model"] == "example-model"
        assert spans[1].name == "External operation"
        for span in spans:
            assert span.resource.attributes["splunk_ao.project.id"] == PROJECT
            assert span.resource.attributes["splunk_ao.logstream.id"] == STREAM
        assert factory.call_count == 2
        assert all(not call.kwargs for call in factory.call_args_list)
    finally:
        provider.shutdown()
        logger.terminate()


def test_env_only_native_spans_use_private_provider(pipeline, monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
    monkeypatch.setattr(otel, "_fallback_provider", None)
    monkeypatch.setattr(otel, "_TRACE_PROVIDER_CONTEXT_VAR", ContextVar("test-provider", default=None))
    monkeypatch.setattr(trace, "get_tracer_provider", trace.ProxyTracerProvider)
    exported = InMemorySpanExporter()
    monkeypatch.setattr("splunk_ao.exporter.otel_pipeline.OTLPSpanExporter", Mock(return_value=exported))
    with otel.start_splunk_ao_span(LlmSpan(name="Native operation", model="example-model")):
        pass
    provider = otel._fallback_provider
    assert provider is not None
    try:
        assert provider.force_flush()
        (span,) = exported.get_finished_spans()
        assert span.name == "Native operation"
        assert span.resource.attributes["splunk_ao.project.name"] == "test-project"
    finally:
        provider.shutdown()


def test_reuse_existing_processor_without_adding_exporter(pipeline, monkeypatch):
    monkeypatch.setattr(SplunkAOLogger, "_create_traces_client", Mock())
    monkeypatch.setattr(logger_module, "build_otel_pipeline_exporter", Mock(side_effect=AssertionError))
    exported = InMemorySpanExporter()
    processor = SimpleSpanProcessor(exported)
    provider = TracerProvider(resource=Resource.create({"splunk_ao.project.id": PROJECT}))
    provider.add_span_processor(processor)
    try:
        with otel.use_opentelemetry_pipeline(provider, processor):
            logger = SplunkAOLogger(project_id=PROJECT, agent_stream_id=STREAM)
            logger.start_trace()
            logger.add_llm_span(input="Question", output="Answer", model="example-model", duration_ns=123)
            logger.conclude()
            logger.terminate()
            with otel.start_splunk_ao_span(LlmSpan(name="Native operation")):
                pass
            assert provider.force_flush()
        spans = exported.get_finished_spans()
        assert len(spans) == 2
        assert spans[0].resource.attributes["splunk_ao.logstream.id"] == STREAM
        assert spans[1].name == "Native operation"
    finally:
        provider.shutdown()


def test_upstream_defaults_and_trace_specific_options(monkeypatch):
    for option in ("ENDPOINT", "PROTOCOL", "HEADERS"):
        monkeypatch.delenv(f"OTEL_EXPORTER_OTLP_{option}", raising=False)
        monkeypatch.delenv(f"OTEL_EXPORTER_OTLP_TRACES_{option}", raising=False)

    exporter = build_otel_pipeline_exporter(RoutingAttrs())
    try:
        assert isinstance(exporter.delegate, GrpcExporter)
        assert exporter.delegate._endpoint == "localhost:4317"
    finally:
        exporter.shutdown()

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://unused.example.test")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://gateway.example.test/custom")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "x-gateway-token=unused")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "x-gateway-token=configured")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TIMEOUT", "9")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_TIMEOUT", "2")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "gzip")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_CERTIFICATE", "/example/gateway-ca.pem")
    exporter = build_otel_pipeline_exporter(RoutingAttrs())
    try:
        assert isinstance(exporter.delegate, HttpExporter)
        assert exporter.delegate._endpoint == "https://gateway.example.test/custom"
        assert exporter.delegate._headers == {"x-gateway-token": "configured"}
        assert exporter.delegate._timeout == 2
        assert exporter.delegate._compression.value == "gzip"
        assert exporter.delegate._certificate_file == "/example/gateway-ca.pem"
    finally:
        exporter.shutdown()


def test_export_flag_is_opt_in(monkeypatch):
    monkeypatch.delenv("SPLUNK_AO_USE_OTEL_PIPELINE", raising=False)
    assert not use_otel_pipeline()
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", "False")
    assert not use_otel_pipeline()
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", "maybe")
    with pytest.raises(ConfigurationError, match="must be true or false"):
        use_otel_pipeline()


def test_otlp_http_sends_protobuf_and_receiver_headers(pipeline, monkeypatch, requests_mock):
    endpoint = "https://gateway.example.test/tenant/otlp"
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", endpoint)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "x-gateway-token=receiver-token")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
    receiver = requests_mock.post(endpoint, content=b"")
    provider = TracerProvider()
    provider.add_span_processor(otel.SplunkAOSpanProcessor(project_id=PROJECT, SpanProcessor=SimpleSpanProcessor))
    try:
        with provider.get_tracer(__name__).start_as_current_span("OTLP operation"):
            pass
    finally:
        provider.shutdown()

    assert receiver.call_count == 1
    request = receiver.last_request
    assert request.headers["content-type"] == "application/x-protobuf"
    assert request.headers["x-gateway-token"] == "receiver-token"
    assert "splunk-ao-api-key" not in request.headers
    (resource,) = ExportTraceServiceRequest.FromString(request.body).resource_spans
    (scope,) = resource.scope_spans
    (span,) = scope.spans
    assert span.name == "OTLP operation"
    assert {attr.key: attr.value.string_value for attr in resource.resource.attributes}[
        "splunk_ao.project.id"
    ] == PROJECT
