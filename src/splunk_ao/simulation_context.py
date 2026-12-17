"""Execution-local span attributes for SDK simulation telemetry."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import UUID

_simulation_ids: ContextVar[tuple[str, str] | None] = ContextVar("simulation_ids", default=None)


@contextmanager
def simulation_span_context(run_id: UUID, scenario_id: UUID) -> Iterator[None]:
    token = _simulation_ids.set((str(run_id), str(scenario_id)))
    try:
        yield
    finally:
        _simulation_ids.reset(token)


def simulation_attributes() -> tuple[tuple[str, str], ...]:
    ids = _simulation_ids.get()
    if ids is None:
        return ()
    run_id, scenario_id = ids
    return (("splunk_ao.simulation.run_id", run_id), ("splunk_ao.simulation.scenario_id", scenario_id))
