"""Private immutable SDK trace declarations."""

import json

TraceAttributes = tuple[tuple[str, str | int | tuple[str, ...]], ...]


def capture_trace_attributes(
    *,
    name: str | None,
    metadata: dict[str, str | bool | int | float | None] | None,
    tags: list[str] | None,
    dataset_input: str | None,
    dataset_output: str | None,
    dataset_metadata: dict[str, str | bool | int | float | None] | None,
) -> TraceAttributes:
    """Freeze the supplied trace fields, including explicitly empty values."""
    attributes: list[tuple[str, str | int | tuple[str, ...]]] = [("splunk_ao.trace.schema_version", 1)]
    if name is not None:
        attributes.append(("splunk_ao.trace.name", name))
    if metadata is not None:
        encoded = json.dumps({key: str(value) for key, value in metadata.items()})
        attributes.append(("splunk_ao.trace.metadata", encoded))
    if tags is not None:
        attributes.append(("splunk_ao.trace.tags", tuple(tags)))
    if dataset_input is not None:
        attributes.append(("splunk_ao.trace.dataset.input", dataset_input))
    if dataset_output is not None:
        attributes.append(("splunk_ao.trace.dataset.output", dataset_output))
    if dataset_metadata is not None:
        encoded = json.dumps({key: str(value) for key, value in dataset_metadata.items()})
        attributes.append(("splunk_ao.trace.dataset.metadata", encoded))
    return tuple(attributes)
