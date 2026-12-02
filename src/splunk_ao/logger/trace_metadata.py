"""Private immutable trace declarations; never propagated as OTel context content."""

import json
from contextvars import ContextVar

from opentelemetry import trace

TraceAttributes = tuple[tuple[str, str | int | tuple[str, ...]], ...]

# One content-free claim per execution context, not a process-wide trace registry.
_declared_trace_id: ContextVar[int | None] = ContextVar("splunk_ao_declared_trace_id", default=None)


def has_trace_declaration() -> bool:
    """Whether the active OTel trace was declared in this execution context."""
    current = trace.get_current_span().get_span_context()
    return current.is_valid and current.trace_id == _declared_trace_id.get()


def claim_trace(trace_id: int) -> None:
    """Remember only the current local declaration's identity."""
    _declared_trace_id.set(trace_id)


def capture_trace_attributes(
    name: str | None, metadata: dict[str, str] | None, tags: list[str] | None
) -> TraceAttributes:
    """Freeze the declared trace name, metadata, and tags."""
    attributes: list[tuple[str, str | int | tuple[str, ...]]] = [("splunk_ao.trace.schema_version", 1)]
    if name is not None:
        attributes.append(("splunk_ao.trace.name", name))
    if metadata is not None:
        attributes.append(("splunk_ao.trace.metadata", json.dumps(metadata)))
    if tags is not None:
        attributes.append(("splunk_ao.trace.tags", tuple(tags)))
    return tuple(attributes)
