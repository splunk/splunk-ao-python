"""In-process context for SDK simulation telemetry."""

import logging
from _thread import LockType
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock, RLock
from uuid import UUID
from weakref import WeakKeyDictionary

from opentelemetry import context as otel_context
from opentelemetry import trace

from splunk_ao.session_context import get_effective_session_id, get_session_selection

_logger = logging.getLogger(__name__)
_RUN_ID = "splunk_ao.simulation.run_id"
_SCENARIO_ID = "splunk_ao.simulation.scenario_id"
_OTEL_KEY = otel_context.create_key("splunk_ao_simulation")


@dataclass
class _SimulationScopeState:
    lock: LockType = field(default_factory=Lock)
    flushes: dict[int, Callable[[], object] | None] = field(default_factory=dict)
    flushed: bool = False
    warned: bool = False


@dataclass(frozen=True)
class SimulationSpanContext:
    """The in-process IDs needed to route and tag a simulation span."""

    project_id: UUID
    agent_stream_id: UUID
    run_id: UUID
    scenario_id: UUID
    session_id: UUID | None = None
    _scope: _SimulationScopeState = field(default_factory=_SimulationScopeState, init=False, repr=False, compare=False)

    def span_attributes(self) -> tuple[tuple[str, str], ...]:
        return ((_RUN_ID, str(self.run_id)), (_SCENARIO_ID, str(self.scenario_id)))

    def warn_experiment_override(self) -> None:
        """Warn once when direct export replaces the configured experiment."""
        with self._scope.lock:
            if self._scope.warned:
                return
            self._scope.warned = True
        _logger.warning("The simulation route overrides the configured experiment destination.")

    def register_flush(self, owner: object, callback: Callable[[], object], *, fallback: bool = False) -> None:
        """Record a logger or processor with completed simulation spans."""
        with self._scope.lock:
            if self._scope.flushed:
                return
            if fallback:
                self._scope.flushes.setdefault(id(owner), callback)
            else:
                self._scope.flushes[id(owner)] = callback

    def mark_flushing(self, owner: object) -> None:
        """Record an explicit flush so new spans can register another flush."""
        with self._scope.lock:
            if not self._scope.flushed:
                self._scope.flushes[id(owner)] = None

    def flush_completed_spans(self) -> None:
        """Flush participants outside the lock so callbacks can export concurrently."""
        with self._scope.lock:
            callbacks = tuple(callback for callback in self._scope.flushes.values() if callback is not None)
            self._scope.flushes.clear()
            self._scope.flushed = True

        for callback in callbacks:
            try:
                if callback() is False:
                    _logger.warning("Could not flush all completed simulation spans.")
            except Exception as error:
                _logger.warning("Could not flush simulation spans: %s", type(error).__name__)


@dataclass
class _SimulationSelection:
    simulation: SimulationSpanContext | None
    active: bool = True


@dataclass(frozen=True)
class _OpenSpanSimulation:
    simulation: SimulationSpanContext
    is_open: Callable[[], bool] | None


_simulation_context: ContextVar[_SimulationSelection | None] = ContextVar("simulation_span_context", default=None)
_open_spans: WeakKeyDictionary[trace.Span, _OpenSpanSimulation] = WeakKeyDictionary()
_open_spans_lock = RLock()


@contextmanager
def simulation_span_context(simulation: SimulationSpanContext | None) -> Iterator[None]:
    """Scope a simulation to local context. A missing simulation explicitly excludes the scope."""
    selection = _SimulationSelection(simulation)
    token = _simulation_context.set(selection)
    otel_token = otel_context.attach(otel_context.set_value(_OTEL_KEY, selection))
    try:
        yield
    finally:
        selection.active = False
        otel_context.detach(otel_token)
        _simulation_context.reset(token)


@contextmanager
def exclude_simulation_spans() -> Iterator[None]:
    """Suppress local and inherited simulation routing within the scope."""
    with simulation_span_context(None):
        yield


def _get_selection(context: otel_context.Context | None = None) -> _SimulationSelection | None:
    current = _simulation_context.get()
    if current is not None and current.active and current.simulation is None:
        return current

    parent = otel_context.get_value(_OTEL_KEY, context)
    if isinstance(parent, _SimulationSelection) and parent.active:
        return parent

    return current if current is not None and current.active else None


def is_simulation_excluded() -> bool:
    """Return whether the current scope explicitly suppresses simulation spans."""
    selection = _get_selection()
    return selection is not None and selection.simulation is None


def remember_open_span_simulation(
    span: trace.Span, simulation: SimulationSpanContext, *, is_open: Callable[[], bool] | None = None
) -> None:
    """Keep captured routing available to children while their actual parent is open."""
    with _open_spans_lock:
        _open_spans[span] = _OpenSpanSimulation(simulation, is_open)


def get_simulation_span_context(
    context: otel_context.Context | None = None, *, inherit_open_parent: bool = True
) -> SimulationSpanContext | None:
    """Resolve a local scope or inherit from an open in-process parent span."""
    selection = _get_selection(context)
    if selection is not None:
        return selection.simulation
    if not inherit_open_parent:
        return None

    parent = trace.get_current_span(context)
    parent_context = parent.get_span_context()
    if not parent_context.is_valid or parent_context.is_remote:
        return None

    with _open_spans_lock:
        inherited = _open_spans.get(parent)
    if inherited is None:
        return None
    is_open = inherited.is_open if inherited.is_open is not None else parent.is_recording
    return inherited.simulation if is_open() else None


def resolve_simulation_conversation_id(
    simulation: SimulationSpanContext | None,
    *,
    context: otel_context.Context | None = None,
    fallback: str | None = None,
) -> str | None:
    """Use the selected simulation's conversation for work inherited outside its scope."""
    if simulation is None or simulation.session_id is None:
        return get_effective_session_id(fallback, context=context)

    simulation_session_id = str(simulation.session_id)
    active_simulation = get_simulation_span_context(inherit_open_parent=False)
    if active_simulation is None or (
        active_simulation is not simulation
        and active_simulation.session_id is not None
        and get_session_selection() == str(active_simulation.session_id)
    ):
        return simulation_session_id

    return get_effective_session_id(simulation_session_id, context=context)


def simulation_attributes(context: otel_context.Context | None = None) -> tuple[tuple[str, str], ...]:
    """Return the local simulation tags for the given span context."""
    simulation = get_simulation_span_context(context)
    return simulation.span_attributes() if simulation is not None else ()
