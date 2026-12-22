"""Immutable OTLP span preparation before serialization."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from functools import partial
from threading import Lock
from typing import Any

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.util.types import Attributes

from splunk_ao.exporter.diagnostics import (
    UNKNOWN_EXPORT_HEALTH,
    DiagnosticOTLPSpanExporter,
    ExportHealth,
    get_export_health,
)
from splunk_ao.simulation_context import SimulationSpanContext

ROUTING_ATTRIBUTE_KEYS = frozenset(
    {
        "splunk_ao.project.name",
        "splunk_ao.project.id",
        "splunk_ao.logstream.name",
        "splunk_ao.logstream.id",
        "splunk_ao.experiment.id",
    }
)
_SIMULATION_ROUTING_ATTRIBUTE_KEYS = ROUTING_ATTRIBUTE_KEYS | {
    "splunk_ao.agentstream.name",
    "splunk_ao.agentstream.id",
    "galileo.project.name",
    "galileo.project.id",
    "galileo.logstream.name",
    "galileo.logstream.id",
    "galileo.experiment.id",
}
# Direct AO ingest accepts at most this many destinations per OTLP request.
_MAX_DESTINATIONS_PER_REQUEST = 16


class _SimulationExportSpan(ReadableSpan):
    """A completed span carrying the destination captured at span start."""

    def __init__(self, simulation: SimulationSpanContext, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.simulation = simulation


def _copy_span(
    span: ReadableSpan,
    resource: Resource,
    attributes: Attributes,
    create_span: Callable[..., ReadableSpan] = ReadableSpan,
) -> ReadableSpan:
    return create_span(
        name=span.name,
        context=span.context,
        parent=span.parent,
        resource=resource,
        attributes=attributes,
        events=span.events,
        links=span.links,
        kind=span.kind,
        status=span.status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


def copy_span_for_export(
    span: ReadableSpan, routing_resource: Resource | None = None, *, route_simulations: bool = False
) -> ReadableSpan:
    """Return an immutable span copy with final attributes and routing."""
    simulation = span.simulation if route_simulations and isinstance(span, _SimulationExportSpan) else None
    routing_keys = _SIMULATION_ROUTING_ATTRIBUTE_KEYS if simulation is not None else ROUTING_ATTRIBUTE_KEYS
    attributes = {key: value for key, value in (span.attributes or {}).items() if key not in routing_keys}
    source_resource = span.resource or Resource({})
    source_attributes = {key: value for key, value in source_resource.attributes.items() if key not in routing_keys}
    if simulation is not None:
        # Preserve detected defaults without reintroducing the configured destination.
        configured_attributes = routing_resource.attributes if routing_resource is not None else {}
        if configured_attributes.get("splunk_ao.experiment.id"):
            simulation.warn_experiment_override()
        resource_attributes = {key: value for key, value in configured_attributes.items() if key not in routing_keys}
        resource_attributes.update(source_attributes)
        resource_attributes["splunk_ao.project.id"] = str(simulation.project_id)
        resource_attributes["splunk_ao.logstream.id"] = str(simulation.agent_stream_id)
        schema_url = source_resource.schema_url or (routing_resource.schema_url if routing_resource is not None else "")
        resource = Resource(resource_attributes, schema_url=schema_url)
    else:
        base_resource = Resource(source_attributes, schema_url=source_resource.schema_url)
        resource = routing_resource.merge(base_resource) if routing_resource is not None else base_resource
    return _copy_span(span, resource, attributes)


def route_simulation_span(span: ReadableSpan, simulation: SimulationSpanContext | None) -> ReadableSpan:
    """Attach simulation tags and carry the captured destination to the exporter."""
    if simulation is None:
        return span
    attributes = {key: value for key, value in (span.attributes or {}).items() if key not in ROUTING_ATTRIBUTE_KEYS}
    attributes.update(simulation.span_attributes())
    return _copy_span(span, span.resource, attributes, partial(_SimulationExportSpan, simulation))


class NormalizingSpanExporter(SpanExporter):
    """Apply SDK routing to completed spans before delegating export."""

    def __init__(
        self, delegate: SpanExporter, routing_resource: Resource | None = None, *, route_simulations: bool = False
    ) -> None:
        self._delegate = delegate
        self._routing_resource = routing_resource
        self._route_simulations = route_simulations
        self._export_lock = Lock()
        self._failed_chunk_health: ExportHealth | None = None

    @property
    def delegate(self) -> SpanExporter:
        """Return the wrapped exporter for SDK composition and diagnostics."""
        return self._delegate

    @property
    def export_health(self) -> ExportHealth:
        """Return acknowledgement health, retaining a failure from a split batch."""
        return self._failed_chunk_health or get_export_health(self._delegate)

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        """Export immutable copies of the supplied spans."""
        if not self._route_simulations:
            return self._delegate.export(tuple(copy_span_for_export(span, self._routing_resource) for span in spans))
        has_simulation = any(isinstance(span, _SimulationExportSpan) for span in spans)
        if isinstance(self._delegate, DiagnosticOTLPSpanExporter):
            if has_simulation:
                return self._delegate._export_batches(self._simulation_batches(spans))
            return self._delegate.export(tuple(copy_span_for_export(span, self._routing_resource) for span in spans))
        with self._export_lock:
            if has_simulation:
                return self._export_simulation_batches(spans)
            try:
                return self._delegate.export(
                    tuple(copy_span_for_export(span, self._routing_resource) for span in spans)
                )
            finally:
                self._failed_chunk_health = None

    def _export_simulation_batches(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        failure_health: ExportHealth | None = None
        try:
            for batch in self._simulation_batches(spans):
                if self._delegate.export(batch) != SpanExportResult.SUCCESS:
                    chunk_health = get_export_health(self._delegate)
                    # Prefer an acknowledged rejection over an unknown transport failure.
                    if failure_health is None or chunk_health.healthy is False:
                        failure_health = chunk_health if chunk_health.healthy is False else UNKNOWN_EXPORT_HEALTH
        finally:
            self._failed_chunk_health = failure_health
        return SpanExportResult.FAILURE if failure_health is not None else SpanExportResult.SUCCESS

    def _simulation_batches(self, spans: Sequence[ReadableSpan]) -> Iterator[tuple[ReadableSpan, ...]]:
        batch: list[ReadableSpan] = []
        destinations: set[tuple[tuple[str, str], ...]] = set()
        for span in spans:
            normalized = copy_span_for_export(span, self._routing_resource, route_simulations=True)
            destination = tuple(
                sorted(
                    (key, value)
                    for key, value in normalized.resource.attributes.items()
                    if key in _SIMULATION_ROUTING_ATTRIBUTE_KEYS and isinstance(value, str) and value
                )
            )
            if destination not in destinations and len(destinations) == _MAX_DESTINATIONS_PER_REQUEST:
                yield tuple(batch)
                batch.clear()
                destinations.clear()
            batch.append(normalized)
            destinations.add(destination)
        if batch:
            yield tuple(batch)

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        """Delegate flushing exactly once."""
        return self._delegate.force_flush(timeout_millis)

    def shutdown(self) -> None:
        """Delegate shutdown exactly once."""
        self._delegate.shutdown()
