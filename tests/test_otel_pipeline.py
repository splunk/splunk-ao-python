import gc
import gzip
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from unittest.mock import AsyncMock, Mock
from uuid import UUID, uuid4

import pytest
from opentelemetry import context, trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter as GrpcExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from splunk_ao import LlmSpan, SplunkAOLogger, otel
from splunk_ao.deployment import StandaloneConfig
from splunk_ao.exporter.config import RoutingAttrs
from splunk_ao.exporter.otel_pipeline import build_otel_pipeline_exporter, use_otel_pipeline
from splunk_ao.exporter.sink import build_span_sink
from splunk_ao.logger import logger as logger_module
from splunk_ao.session_context import get_session_selection, restore_session_selection, set_session_context
from splunk_ao.shared.exceptions import ConfigurationError
from splunk_ao.simulation_context import SimulationSpanContext, exclude_simulation_spans, simulation_span_context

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


def test_upstream_grpc_default(monkeypatch):
    for option in ("ENDPOINT", "PROTOCOL", "HEADERS"):
        monkeypatch.delenv(f"OTEL_EXPORTER_OTLP_{option}", raising=False)
        monkeypatch.delenv(f"OTEL_EXPORTER_OTLP_TRACES_{option}", raising=False)

    exporter = build_otel_pipeline_exporter(RoutingAttrs())
    try:
        assert isinstance(exporter.delegate, GrpcExporter)
        assert exporter.delegate._endpoint == "localhost:4317"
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


def test_otlp_http_sends_protobuf_with_trace_specific_options(pipeline, monkeypatch, requests_mock):
    endpoint = "https://gateway.example.test/tenant/otlp"
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://unused.example.test")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_HEADERS", "x-gateway-token=unused")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TIMEOUT", "9")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", endpoint)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL", "http/protobuf")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_HEADERS", "x-gateway-token=receiver-token")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_TIMEOUT", "2")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "gzip")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_CERTIFICATE", "/example/gateway-ca.pem")
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    receiver = requests_mock.post(endpoint, content=b"")
    provider = TracerProvider()
    provider.add_span_processor(otel.SplunkAOSpanProcessor(project_id=PROJECT, SpanProcessor=SimpleSpanProcessor))
    simulation = SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4())
    try:
        with simulation_span_context(simulation), provider.get_tracer(__name__).start_as_current_span("OTLP operation"):
            pass
    finally:
        provider.shutdown()

    assert receiver.call_count == 1
    request = receiver.last_request
    assert request.headers["content-type"] == "application/x-protobuf"
    assert request.headers["content-encoding"] == "gzip"
    assert request.headers["x-gateway-token"] == "receiver-token"
    assert "splunk-ao-api-key" not in request.headers
    assert 0 < request.timeout <= 2
    assert request.verify == "/example/gateway-ca.pem"
    (resource,) = ExportTraceServiceRequest.FromString(gzip.decompress(request.body)).resource_spans
    (scope,) = resource.scope_spans
    (span,) = scope.spans
    assert span.name == "OTLP operation"
    resource_attributes = {attr.key: attr.value.string_value for attr in resource.resource.attributes}
    assert resource_attributes["splunk_ao.project.id"] == PROJECT
    assert resource_attributes.get("splunk_ao.logstream.id") != str(simulation.agent_stream_id)
    span_attributes = {attr.key: attr.value.string_value for attr in span.attributes}
    assert span_attributes["splunk_ao.simulation.run_id"] == str(simulation.run_id)
    assert span_attributes["splunk_ao.simulation.scenario_id"] == str(simulation.scenario_id)


def test_simulation_routes_stay_with_native_spans_in_one_direct_otlp_batch(monkeypatch, requests_mock):
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", "false")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
    monkeypatch.setenv("OTEL_BSP_SCHEDULE_DELAY", "60000")
    monkeypatch.setenv("OTEL_BSP_MAX_EXPORT_BATCH_SIZE", "512")
    deployment = StandaloneConfig.from_env()
    receiver = requests_mock.post(deployment.otlp_endpoint, content=b"")
    local = SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4())
    background = SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4(), session_id=uuid4())
    resource_stream_alias = str(uuid4())
    resource_experiment_alias = str(uuid4())
    schema_url = "https://opentelemetry.io/schemas/1.38.0"
    provider = TracerProvider(
        resource=Resource(
            {
                "service.name": "checkout",
                "splunk_ao.agentstream.id": resource_stream_alias,
                "galileo.experiment.id": resource_experiment_alias,
            },
            schema_url=schema_url,
        )
    )
    provider.add_span_processor(otel.SplunkAOSpanProcessor(project_id=PROJECT, agent_stream_id=STREAM))
    tracer = provider.get_tracer(__name__)
    try:
        # Given: local simulation work with an explicitly supplied context.
        with simulation_span_context(local):
            local_span = tracer.start_span("local", context=context.Context())
        # When: both simulations and an ordinary span are exported in one batch.
        local_span.end()
        with ThreadPoolExecutor(max_workers=1) as executor, simulation_span_context(background):
            worker_context = context.get_current()
            executor.submit(lambda: tracer.start_span("background", context=worker_context).end()).result()
        tracer.start_span(
            "ordinary",
            attributes={
                "splunk_ao.project.id": str(background.project_id),
                "splunk_ao.agentstream.id": str(background.agent_stream_id),
            },
        ).end()
        assert provider.force_flush()
    finally:
        provider.shutdown()

    # Then: the one request has three distinct Resources and keeps its configured auth.
    assert receiver.call_count == 1
    assert receiver.last_request.headers["splunk-ao-api-key"] == deployment.api_key.get_secret_value()
    resources = ExportTraceServiceRequest.FromString(receiver.last_request.body).resource_spans
    assert len(resources) == 3
    encoded = {}
    for group in resources:
        assert group.schema_url == schema_url
        resource = {item.key: item.value.string_value for item in group.resource.attributes}
        assert resource["service.name"] == "checkout"
        for scope in group.scope_spans:
            for span in scope.spans:
                attrs = {item.key: item.value.string_value for item in span.attributes}
                encoded[span.name] = (resource, attrs)

    for name, simulation in (("local", local), ("background", background)):
        resource, attrs = encoded[name]
        assert resource["splunk_ao.project.id"] == str(simulation.project_id)
        assert resource["splunk_ao.logstream.id"] == str(simulation.agent_stream_id)
        assert "splunk_ao.agentstream.id" not in resource
        assert "galileo.experiment.id" not in resource
        assert attrs["splunk_ao.simulation.run_id"] == str(simulation.run_id)
        assert attrs["splunk_ao.simulation.scenario_id"] == str(simulation.scenario_id)
    ordinary_resource, ordinary_attrs = encoded["ordinary"]
    assert ordinary_resource["splunk_ao.project.id"] == PROJECT
    assert ordinary_resource["splunk_ao.logstream.id"] == STREAM
    assert ordinary_resource["splunk_ao.agentstream.id"] == resource_stream_alias
    assert ordinary_resource["galileo.experiment.id"] == resource_experiment_alias
    assert "splunk_ao.project.id" not in ordinary_attrs
    assert ordinary_attrs["splunk_ao.agentstream.id"] == str(background.agent_stream_id)
    assert "splunk_ao.simulation.run_id" not in ordinary_attrs
    assert "splunk_ao.simulation.scenario_id" not in ordinary_attrs
    assert encoded["background"][1]["gen_ai.conversation.id"] == str(background.session_id)


def test_simulation_exports_split_direct_batches_with_more_than_sixteen_destinations(monkeypatch, requests_mock):
    monkeypatch.setenv("SPLUNK_AO_USE_OTEL_PIPELINE", "false")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_COMPRESSION", "none")
    monkeypatch.setenv("OTEL_BSP_SCHEDULE_DELAY", "60000")
    monkeypatch.setenv("OTEL_BSP_MAX_EXPORT_BATCH_SIZE", "512")
    receiver = requests_mock.post(StandaloneConfig.from_env().otlp_endpoint, content=b"")
    provider = TracerProvider()
    provider.add_span_processor(otel.SplunkAOSpanProcessor(project_id=PROJECT, agent_stream_id=STREAM))
    tracer = provider.get_tracer(__name__)
    try:
        # Given: 17 destinations with two spans each, plus one ordinary span.
        # When: all spans are flushed together.
        for _ in range(17):
            simulation = SimulationSpanContext(UUID(PROJECT), uuid4(), uuid4(), uuid4())
            with simulation_span_context(simulation):
                tracer.start_span("first").end()
                tracer.start_span("second").end()
        tracer.start_span("ordinary").end()
        assert provider.force_flush()
    finally:
        provider.shutdown()

    # Then: no request exceeds the routing limit or loses spans.
    requests = [ExportTraceServiceRequest.FromString(request.body) for request in receiver.request_history]
    assert [len(request.resource_spans) for request in requests] == [16, 2]
    assert (
        sum(
            len(scope.spans)
            for request in requests
            for resource in request.resource_spans
            for scope in resource.scope_spans
        )
        == 35
    )


def test_plain_simulation_processor_adds_tags_without_changing_provider_resource():
    provider = TracerProvider(resource=Resource({"service.name": "billing"}))
    exporter = InMemorySpanExporter()
    provider.add_span_processor(otel.SimulationSpanProcessor())
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    simulation = SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4())
    try:
        with simulation_span_context(simulation):
            provider.get_tracer(__name__).start_span("plain").end()
        (span,) = exporter.get_finished_spans()
        assert dict(span.attributes or {}) == dict(simulation.span_attributes())
        assert dict(span.resource.attributes) == {"service.name": "billing"}
    finally:
        provider.shutdown()


def test_late_native_child_inherits_simulation_while_its_parent_is_open():
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(otel.SplunkAOSpanProcessor(_exporter=exporter, SpanProcessor=SimpleSpanProcessor))
    tracer = provider.get_tracer(__name__)
    simulation = SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4(), session_id=uuid4())
    previous_session = get_session_selection()
    try:
        # Given: a native parent that outlives the simulation block.
        with simulation_span_context(simulation):
            parent = tracer.start_span("parent")
            parent_context = trace.set_span_in_context(parent)

        # When: the caller resumes its ordinary conversation and starts children after the block.
        set_session_context("ordinary-conversation")
        with exclude_simulation_spans():
            tracer.start_span("excluded", context=parent_context).end()
        tracer.start_span("late", context=parent_context).end()
        parent.end()
        tracer.start_span("after-parent", context=parent_context).end()

        # Then: only a child of the open parent inherits the simulation.
        spans = {span.name: span for span in exporter.get_finished_spans()}
        assert spans["late"].attributes["splunk_ao.simulation.run_id"] == str(simulation.run_id)
        assert spans["late"].attributes["gen_ai.conversation.id"] == str(simulation.session_id)
        assert "splunk_ao.simulation.run_id" not in spans["excluded"].attributes
        assert "splunk_ao.simulation.run_id" not in spans["after-parent"].attributes
        assert spans["after-parent"].attributes["gen_ai.conversation.id"] == "ordinary-conversation"
    finally:
        restore_session_selection(previous_session)
        provider.shutdown()


def test_native_processor_releases_unfinished_simulation_route_during_a_route_update():
    provider = TracerProvider()
    processor = otel.SplunkAOSpanProcessor(_exporter=InMemorySpanExporter())
    provider.add_span_processor(processor)
    try:
        with simulation_span_context(SimulationSpanContext(uuid4(), uuid4(), uuid4(), uuid4())):
            unfinished = provider.get_tracer(__name__).start_span("unfinished")
        assert len(processor._simulation_routes) == 1
        with processor._simulation_routes_lock:
            # Detect a non-reentrant lock before triggering the cleanup callback.
            assert processor._simulation_routes_lock.acquire(blocking=False)
            processor._simulation_routes_lock.release()
            del unfinished
            gc.collect()
            assert not processor._simulation_routes
    finally:
        provider.shutdown()
