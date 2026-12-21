from __future__ import annotations

import json
import logging
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from contextvars import Context, ContextVar
from threading import Lock
from typing import Any, Protocol, cast

from opentelemetry import context, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import ReadableSpan, Span, SpanProcessor
from opentelemetry.sdk.trace import TracerProvider as SDKTracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult
from opentelemetry.trace import Tracer

from galileo_core.schemas.logging.span import AgentSpan, WorkflowSpan
from galileo_core.schemas.logging.span import Span as SplunkAOSpan
from splunk_ao.config import SplunkAOConfig
from splunk_ao.converter import build_span_attributes
from splunk_ao.decorator import (
    _agent_stream_context,
    _dataset_input_context,
    _dataset_metadata_context,
    _dataset_output_context,
    _experiment_id_context,
    _project_context,
)
from splunk_ao.deployment import DeploymentMode, O11yConfig, StandaloneConfig, resolve_deployment
from splunk_ao.exporter import (
    ExportHealth,
    RoutingAttrs,
    build_o11y_exporter,
    build_standalone_exporter,
    resolve_routing,
)
from splunk_ao.exporter.diagnostics import get_export_health
from splunk_ao.exporter.otel_pipeline import application_span_processor, build_otel_pipeline_exporter, use_otel_pipeline
from splunk_ao.session_context import get_effective_session_id
from splunk_ao.shared.exceptions import ConfigurationError
from splunk_ao.simulation_context import simulation_attributes

logger = logging.getLogger(__name__)

GEN_AI_CONVERSATION_ROOT = "gen_ai.conversation_root"


class TracerProvider(Protocol):
    def add_span_processor(self, span_processor: Any) -> None: ...

    def get_tracer(
        self,
        instrumenting_module_name: str,
        instrumenting_library_version: str | None = None,
        schema_url: str | None = None,
        attributes: Any | None = None,
    ) -> Tracer: ...


_TRACE_PROVIDER_CONTEXT_VAR: ContextVar[TracerProvider | None] = ContextVar("splunk_ao_trace_provider", default=None)
_fallback_provider: SDKTracerProvider | None = None
_fallback_provider_lock = Lock()

_LEGACY_ROUTING_OPTIONS = {"logstream": "agentstream", "log_stream_id": "agent_stream_id"}


def _reject_legacy_routing_options(options: dict[str, Any]) -> None:
    for legacy_name, replacement in _LEGACY_ROUTING_OPTIONS.items():
        if legacy_name in options:
            raise TypeError(f"{legacy_name} is not supported; use {replacement}")


def _resolve_routing(
    deployment: DeploymentMode,
    project: str | None,
    project_id: str | None,
    agentstream: str | None,
    agent_stream_id: str | None,
    experiment_id: str | None,
) -> RoutingAttrs:
    """Capture routing once for one exporter without resolving names to IDs."""
    return resolve_routing(
        deployment,
        project=project,
        project_id=project_id,
        agent_stream=agentstream,
        agent_stream_id=agent_stream_id,
        experiment_id=experiment_id,
        context_project=_project_context.get(None),
        context_agent_stream=_agent_stream_context.get(None),
        context_experiment_id=_experiment_id_context.get(None),
    )


class SplunkAOOTLPExporter(SpanExporter):
    """
    OpenTelemetry OTLP span exporter preconfigured for Splunk AO.

    This exporter wraps the standard OTLPSpanExporter with deployment-aware
    configuration, authentication, and immutable routing. For most applications, use
    SplunkAOSpanProcessor instead, which provides a complete tracing solution.

    Routing is captured when the exporter is constructed and remains fixed for its
    lifetime. Applications that export to multiple destinations must use a separate
    exporter and span processor for each destination.
    """

    def __init__(
        self,
        project: str | None = None,
        project_id: str | None = None,
        agentstream: str | None = None,
        agent_stream_id: str | None = None,
        experiment_id: str | None = None,
        *,
        _exporter_factory: Callable[..., SpanExporter] | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the Splunk AO OTLP exporter with deployment-aware configuration.

        Parameters
        ----------
        project, project_id : str, optional
            Target project name or ID.
        agentstream, agent_stream_id : str, optional
            Target agent-stream name or ID.
        experiment_id : str, optional
            Target experiment ID. Takes precedence over agent-stream routing.
        **kwargs
            Additional configuration options passed to the underlying OTLPSpanExporter.

        Raises
        ------
        ValueError
            When configuration is not properly initialized with required credentials.
        """
        _reject_legacy_routing_options(kwargs)
        export_via_otel = use_otel_pipeline()
        deployment = resolve_deployment() if export_via_otel else SplunkAOConfig.get().resolve_deployment()
        self._routing = _resolve_routing(deployment, project, project_id, agentstream, agent_stream_id, experiment_id)
        if export_via_otel:
            self._delegate = build_otel_pipeline_exporter(self._routing, _exporter_factory, **kwargs)
        elif deployment == DeploymentMode.O11Y:
            self._delegate = build_o11y_exporter(
                O11yConfig.from_env(), self._routing, _exporter_factory or OTLPSpanExporter, **kwargs
            )
        else:
            self._delegate = build_standalone_exporter(
                StandaloneConfig.from_env(), self._routing, _exporter_factory or OTLPSpanExporter, **kwargs
            )

        self.project = self._routing.project_name
        self.project_id = self._routing.project_id
        self.agentstream = self._routing.agent_stream_name
        self.agent_stream_id = self._routing.agent_stream_id
        self.experiment_id = self._routing.experiment_id

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        """Export through the shared immutable normalization pipeline."""
        return self._delegate.export(spans)

    @property
    def export_health(self) -> ExportHealth:
        """Return the current receiver-acknowledgement health snapshot."""
        return get_export_health(self._delegate)

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        """Flush the delegate exporter."""
        return self._delegate.force_flush(timeout_millis)

    def shutdown(self) -> None:
        """Shut down the delegate exporter."""
        self._delegate.shutdown()


class SplunkAOSpanProcessor(SpanProcessor):
    """
    Complete OpenTelemetry span processor with integrated Splunk AO export functionality.

    This processor combines span processing and export capabilities into a single
    component that can be directly attached to any OpenTelemetry TracerProvider.
    It handles the complete lifecycle of spans from creation to export to Splunk AO.
    Project, agent-stream, and experiment routing is fixed when the processor's exporter
    is constructed. Use separate processors and exporters for separate destinations.

    Examples
    --------
    >>> from opentelemetry.sdk.trace import TracerProvider
    >>> tracer_provider = TracerProvider()
    >>> processor = add_splunk_ao_span_processor(tracer_provider, project="my-project")
    """

    def __init__(
        self,
        project: str | None = None,
        project_id: str | None = None,
        agentstream: str | None = None,
        agent_stream_id: str | None = None,
        experiment_id: str | None = None,
        SpanProcessor: type | None = None,
        *,
        _exporter: SpanExporter | None = None,
        _exporter_factory: Callable[..., SpanExporter] | None = None,
        **kwargs: Any,
    ) -> None:
        """
        Initialize the Splunk AO span processor with export configuration.

        Parameters
        ----------
        project, project_id : str, optional
            Target project name or ID.
        agentstream, agent_stream_id : str, optional
            Target agent-stream name or ID.
        experiment_id : str, optional
            Target experiment ID. Takes precedence over agent-stream routing.
        SpanProcessor : type, optional
            Custom span processor class. Defaults to BatchSpanProcessor for optimal performance.

        Raises
        ------
        ValueError
            When a prebuilt exporter is combined with exporter configuration options.
        """
        _reject_legacy_routing_options(kwargs)
        routing_provided = any(
            value is not None for value in (project, project_id, agentstream, agent_stream_id, experiment_id)
        )
        if _exporter is not None and (routing_provided or kwargs):
            raise ValueError("Routing and OTLP exporter options cannot be used with _exporter")

        self._exporter = (
            _exporter
            if _exporter is not None
            else SplunkAOOTLPExporter(
                project=project,
                project_id=project_id,
                agentstream=agentstream,
                agent_stream_id=agent_stream_id,
                experiment_id=experiment_id,
                _exporter_factory=_exporter_factory,
                **kwargs,
            )
        )
        self._project = getattr(self._exporter, "project", project)
        self._agentstream = getattr(self._exporter, "agentstream", agentstream)

        if SpanProcessor is None:
            SpanProcessor = BatchSpanProcessor

        self._processor = SpanProcessor(self._exporter)

    def on_start(self, span: Span, parent_context: context.Context | None = None) -> None:
        """Handle span start events by delegating to the underlying processor."""
        session_id = get_effective_session_id(context=parent_context)

        if session_id:
            span.set_attribute("gen_ai.conversation.id", session_id)

        for key, value in simulation_attributes():
            span.set_attribute(key, value)

        # Set dataset attributes for ground truth/reference output support
        _apply_dataset_attributes(
            span,
            _dataset_input_context.get(None),
            _dataset_output_context.get(None),
            _dataset_metadata_context.get(None),
        )

        self._processor.on_start(span, parent_context)

    def on_end(self, span: ReadableSpan) -> None:
        """Handle span completion events by delegating to the underlying processor."""
        self._processor.on_end(span)

    def shutdown(self) -> None:
        """Gracefully shutdown the processor and flush any remaining spans."""
        self._processor.shutdown()
        logger.info(
            "Splunk AO span processor shutdown for project %s and agentstream %s", self._project, self._agentstream
        )

    def force_flush(self, timeout_millis: int = 40000) -> bool:
        """Force immediate export of all pending spans with specified timeout."""
        return self._processor.force_flush(timeout_millis)

    @property
    def export_health(self) -> ExportHealth:
        """Return the current receiver-acknowledgement health snapshot."""
        return get_export_health(self._exporter)

    @property
    def exporter(self) -> SpanExporter:
        """Access to the underlying Splunk AO OTLP exporter instance."""
        return self._exporter

    @property
    def processor(self) -> SpanProcessor:
        """Access to the underlying OpenTelemetry span processor instance."""
        return self._processor


def add_splunk_ao_span_processor(
    tracer_provider: TracerProvider, processor: SplunkAOSpanProcessor | None = None, **processor_kwargs: Any
) -> SplunkAOSpanProcessor:
    """Construct or accept, register, and return a Splunk AO span processor."""
    if processor is not None and processor_kwargs:
        raise ValueError("processor_kwargs cannot be used with an existing processor")

    resolved_processor = processor if processor is not None else SplunkAOSpanProcessor(**processor_kwargs)
    tracer_provider.add_span_processor(resolved_processor)
    _TRACE_PROVIDER_CONTEXT_VAR.set(tracer_provider)
    return resolved_processor


def _apply_dataset_attributes(
    span: trace.Span, dataset_input: str | None, dataset_output: str | None, dataset_metadata: dict[str, Any] | None
) -> None:
    """Write dataset context attributes onto a span."""
    if dataset_input is not None:
        span.set_attribute("splunk_ao.dataset.input", dataset_input)
    if dataset_output is not None:
        span.set_attribute("splunk_ao.dataset.output", dataset_output)
    if dataset_metadata is not None:
        span.set_attribute("splunk_ao.dataset.metadata", json.dumps(dataset_metadata))


@contextmanager
def use_opentelemetry_pipeline(
    tracer_provider: SDKTracerProvider, span_processor: SpanProcessor
) -> Generator[None, None, None]:
    """Use an application-owned provider and its already registered processor.

    Enter before creating the SDK loggers that should use this pipeline. The
    application owns provider shutdown. Native OTel routing follows the
    provider's Resource. Converted logger spans carry their SDK routing.
    """
    if not use_otel_pipeline():
        raise ConfigurationError("Set SPLUNK_AO_USE_OTEL_PIPELINE=true to reuse an OpenTelemetry pipeline.")
    provider_token = _TRACE_PROVIDER_CONTEXT_VAR.set(tracer_provider)
    processor_token = application_span_processor.set(span_processor)
    try:
        yield
    finally:
        application_span_processor.reset(processor_token)
        _TRACE_PROVIDER_CONTEXT_VAR.reset(provider_token)


def _get_fallback_provider() -> SDKTracerProvider:
    """Initialize the SDK-owned native provider once without setting a global provider."""
    global _fallback_provider
    with _fallback_provider_lock:
        if _fallback_provider is None:
            # Capture environment routing instead of the first caller's active routing scope.
            processor = Context().run(SplunkAOSpanProcessor)
            provider = SDKTracerProvider()
            provider.add_span_processor(processor)
            _fallback_provider = provider
        return _fallback_provider


@contextmanager
def start_splunk_ao_span(splunk_ao_span: SplunkAOSpan) -> Generator[trace.Span, Any, None]:
    tracer_provider = _TRACE_PROVIDER_CONTEXT_VAR.get()
    if use_otel_pipeline() and (tracer_provider is None or isinstance(tracer_provider, trace.ProxyTracerProvider)):
        tracer_provider = _get_fallback_provider()
    if tracer_provider is None:
        tracer_provider = trace.get_tracer_provider()
        _TRACE_PROVIDER_CONTEXT_VAR.set(cast(TracerProvider, tracer_provider))
    tracer = tracer_provider.get_tracer("splunk-ao-tracer")
    is_conversation_root = not trace.get_current_span().get_span_context().is_valid and isinstance(
        splunk_ao_span, WorkflowSpan | AgentSpan
    )
    session_id = get_effective_session_id()
    with tracer.start_as_current_span(splunk_ao_span.name) as span:
        try:
            yield span
        finally:
            try:
                attributes = build_span_attributes(splunk_ao_span, session_id)
                if is_conversation_root:
                    attributes[GEN_AI_CONVERSATION_ROOT] = True
                for key, value in attributes.items():
                    span.set_attribute(key, value)
            except Exception:
                logger.warning("Failed to finalize Splunk AO span attributes", exc_info=True)
