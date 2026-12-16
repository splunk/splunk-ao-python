"""OTLP transport for the application's OpenTelemetry pipeline."""

import os
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.sdk.trace.export import SpanExporter

from splunk_ao.exporter.config import RoutingAttrs, create_otel_resource
from splunk_ao.exporter.span_transform import NormalizingSpanExporter
from splunk_ao.shared.exceptions import ConfigurationError

application_span_processor: ContextVar[SpanProcessor | None] = ContextVar(
    "splunk_ao_application_span_processor", default=None
)


def use_otel_pipeline() -> bool:
    """Read the opt-in without affecting deployment detection."""
    value = os.environ.get("SPLUNK_AO_USE_OTEL_PIPELINE", "false").strip().lower()
    if value not in ("true", "false"):
        raise ConfigurationError("SPLUNK_AO_USE_OTEL_PIPELINE must be true or false.")
    return value == "true"


def build_otel_pipeline_exporter(
    routing: RoutingAttrs, exporter_factory: Callable[..., SpanExporter] | None = None, **kwargs: Any
) -> NormalizingSpanExporter:
    """Let the upstream exporter resolve its endpoint, auth and transport settings."""
    protocol = (
        os.environ.get("OTEL_EXPORTER_OTLP_TRACES_PROTOCOL") or os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL") or "grpc"
    ).strip()
    if protocol not in ("grpc", "http/protobuf"):
        raise ConfigurationError("OTLP traces protocol must be grpc or http/protobuf.")
    if exporter_factory is None:
        if protocol == "grpc":
            # Load the gRPC runtime only when it is selected.
            from opentelemetry.exporter.otlp.proto.grpc import trace_exporter  # noqa: PLC0415

            exporter_factory = trace_exporter.OTLPSpanExporter
        else:
            exporter_factory = OTLPSpanExporter
    return NormalizingSpanExporter(exporter_factory(**kwargs), create_otel_resource(routing))
