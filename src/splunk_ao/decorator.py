"""
Splunk AO Decorator Module.

This module provides decorators for logging and tracing function calls in your application.
Decorators allow you to add logging functionality to your existing code with minimal changes.

How to use decorators:

1. Basic usage - decorate any function to log its execution:
   ```python
   from splunk_ao import log

   @log
   def my_function(arg1, arg2):
       return arg1 + arg2
   ```

2. You can annotate your logs to help categorize and search logs later on:
   ```python
   @log(span_type="llm", name="GPT-4 Call")
   def call_llm(prompt, temperature=0.7):
       # LLM call implementation
       return response
   ```
    In this case, we are using:
    1. span_type - This groups the logs here into the "llm" category.
    2. name - This assigns a searchable name to all logs within this function.


3. Using context manager for grouping related operations:
   ```python
   from splunk_ao import splunk_ao_context

   with splunk_ao_context(project="my-project", agent_stream="production"):
       result1 = my_function()
       result2 = another_function()
   ```

Setup requirements:
- Splunk AO API key must be set (via environment variable SPLUNK_AO_API_KEY or programmatically)
- Project and Log Stream names should be defined if using the `log` decorator (either via environment variables SPLUNK_AO_PROJECT and SPLUNK_AO_AGENT_STREAM, or via `splunk_ao_context.init()`)

For more examples and detailed usage, see the Splunk AO SDK documentation.
"""

import asyncio
import inspect
import json
import logging
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import ExitStack, contextmanager, nullcontext
from contextvars import Context, ContextVar, copy_context
from dataclasses import dataclass, replace
from functools import wraps
from types import TracebackType
from typing import Any, TypeVar, cast, overload

from opentelemetry import context as otel_context
from opentelemetry import trace as otel_trace
from typing_extensions import ParamSpec

from galileo_core.schemas.logging.span import StepWithChildSpans, ToolSpan, WorkflowSpan
from galileo_core.schemas.logging.trace import Trace
from splunk_ao.constants import LoggerModeType
from splunk_ao.logger import SplunkAOLogger
from splunk_ao.logger.logger import _otel_context_state
from splunk_ao.schema.content_blocks import is_content_block_list
from splunk_ao.schema.datasets import DatasetRecord
from splunk_ao.schema.metrics import LocalMetricConfig
from splunk_ao.schema.simulations import SimulationSession
from splunk_ao.schema.trace import SPAN_TYPE
from splunk_ao.session_context import (
    SessionSelection,
    _session_id_context,  # noqa: F401  # retained as a private compatibility re-export
    clear_session_context,
    explicit_session_id,
    get_session_selection,
    restore_session_selection,
    set_session_context,
)
from splunk_ao.shared.exceptions import ConfigurationError
from splunk_ao.simulation_context import SimulationSpanContext, exclude_simulation_spans, is_simulation_excluded
from splunk_ao.utils import _get_timestamp
from splunk_ao.utils.env_helpers import _get_mode_or_default
from splunk_ao.utils.serialization import EventSerializer, convert_time_delta_to_ns, serialize_to_str
from splunk_ao.utils.singleton import SplunkAOLoggerSingleton
from splunk_ao.utils.span_utils import is_concludable_span_type, is_textual_span_type

_logger = logging.getLogger(__name__)


# For users with mypy type checking, we need to define a TypeVar for the decorated function
# Otherwise, mypy will infer the return type of the decorated function as Any
# Docs: https://mypy.readthedocs.io/en/stable/generics.html#declaring-decorators
F = TypeVar("F", bound=Callable[..., Any])

P = ParamSpec("P")
R = TypeVar("R")

# TODO: We should have the context variables store valid values not optional values.
# Context variables for current values
_project_context: ContextVar[str | None] = ContextVar("project_context", default=None)
_project_id_context: ContextVar[str | None] = ContextVar("project_id_context", default=None)
_agent_stream_context: ContextVar[str | None] = ContextVar("log_stream_context", default=None)
_agent_stream_id_context: ContextVar[str | None] = ContextVar("agent_stream_id_context", default=None)
_trace_context: ContextVar[Trace | None] = ContextVar("trace_context", default=None)
_experiment_id_context: ContextVar[str | None] = ContextVar("experiment_id_context", default=None)
_span_stack_context: ContextVar[list[WorkflowSpan] | None] = ContextVar("span_stack_context", default=None)
_mode_context: ContextVar[LoggerModeType | None] = ContextVar("mode_context", default=None)
_simulation_session_context: ContextVar[SimulationSession | None] = ContextVar(
    "simulation_session_context", default=None
)
# Context variables for dataset fields (ground truth/reference output)
# These allow setting ground truth data that will be attached to all spans
# created within the context, enabling scorers that require reference output.
_dataset_input_context: ContextVar[str | None] = ContextVar("dataset_input_context", default=None)
_dataset_output_context: ContextVar[str | None] = ContextVar("dataset_output_context", default=None)
_dataset_metadata_context: ContextVar[dict[str, str] | None] = ContextVar("dataset_metadata_context", default=None)

# Stack variables for storing previous values (for proper nesting)
_project_stack: ContextVar[list[str | None] | None] = ContextVar("project_stack", default=None)
_agent_stream_stack: ContextVar[list[str | None] | None] = ContextVar("log_stream_stack", default=None)
_routing_scope_stack: ContextVar[tuple[tuple[str | None, str | None, ExitStack | None], ...]] = ContextVar(
    "routing_scope_stack", default=()
)
_trace_stack: ContextVar[list[Trace | None] | None] = ContextVar("trace_stack", default=None)
_experiment_id_stack: ContextVar[list[str | None] | None] = ContextVar("experiment_id_stack", default=None)
_session_id_stack: ContextVar[list[SessionSelection] | None] = ContextVar("session_id_stack", default=None)
_mode_stack: ContextVar[list[LoggerModeType] | None] = ContextVar("mode_stack", default=None)
_span_stack_stack: ContextVar[list[list[WorkflowSpan]] | None] = ContextVar("span_stack_stack", default=None)


@dataclass(frozen=True)
class _CallState:
    logger: SplunkAOLogger
    trace: Trace
    owns_trace: bool
    set_trace_context: bool
    span_stack_depth: int
    span: StepWithChildSpans | None = None
    scope: ExitStack | None = None


def _get_or_init_list(context_var: ContextVar, default_factory: Callable = list) -> list:
    """Helper function to get or initialize a context variable with a list."""
    value = context_var.get()
    if value is None:
        value = default_factory()
        context_var.set(value)
    return value


def _get_active_simulation_session() -> SimulationSession | None:
    """Return the simulation session when the active logging context still selects it."""
    session = _simulation_session_context.get()
    if (
        session is not None
        and not is_simulation_excluded()
        and _project_context.get() == session.project_name
        and _agent_stream_context.get() == session.agent_stream_name
        and _experiment_id_context.get() is None
        and get_session_selection() == str(session.simulation_session_id)
    ):
        return session
    return None


@contextmanager
def _simulation_logging_context(
    session: SimulationSession, simulation: SimulationSpanContext, *, should_flush: bool
) -> Generator[None, None, None]:
    """Scope a simulation without changing shared logger session state."""
    mode = _mode_context.get() or _get_mode_or_default(None)
    previous_session = _simulation_session_context.get()
    destination = {"project_id": str(session.project_id), "agent_stream_id": str(session.agent_stream_id)}
    with ExitStack() as restore:
        restore.callback(_project_context.reset, _project_context.set(session.project_name))
        restore.callback(_project_id_context.reset, _project_id_context.set(None))
        restore.callback(_agent_stream_context.reset, _agent_stream_context.set(session.agent_stream_name))
        restore.callback(_agent_stream_id_context.reset, _agent_stream_id_context.set(None))
        restore.callback(_experiment_id_context.reset, _experiment_id_context.set(None))
        restore.callback(_mode_context.reset, _mode_context.set(mode))
        restore.callback(_simulation_session_context.reset, _simulation_session_context.set(session))
        if previous_session is None or previous_session.simulation_session_id != session.simulation_session_id:
            try:
                logger = SplunkAOLoggerSingleton().get_existing(**destination, mode=mode)
            except ConfigurationError:
                logger = None
            isolate_parent = (
                previous_session is not None
                or _trace_context.get() is not None
                or (logger is not None and logger.current_parent() is not None)
            )
            restore.callback(_trace_context.reset, _trace_context.set(None))
            restore.callback(_span_stack_context.reset, _span_stack_context.set([]))
            if isolate_parent:
                context = otel_trace.set_span_in_context(otel_trace.INVALID_SPAN)
                restore.callback(otel_context.detach, otel_context.attach(context))
                restore.callback(_otel_context_state.reset, _otel_context_state.set(None))
                if logger is not None:
                    # Isolate the proprietary parent without consuming the caller's OTel activation tokens.
                    parent_context = logger._parent_context_var
                    restore.callback(parent_context.reset, parent_context.set(None))
        restore.callback(restore_session_selection, get_session_selection())
        set_session_context(str(session.simulation_session_id))
        try:
            yield
        finally:
            if should_flush:
                try:
                    logger = SplunkAOLoggerSingleton().get_existing(**destination, mode=mode)
                    if logger is not None:
                        simulation.register_flush(logger, logger.flush, fallback=True)
                except Exception as error:
                    _logger.warning("Could not flush simulation spans: %s", type(error).__name__)
                simulation.flush_completed_spans()


class SplunkAODecorator:
    """
    Main decorator class that provides both decorator and context manager functionality
    for logging and tracing in Splunk AO.

    This class can be used as:
    1. A function decorator via the `log` method
    2. A context manager via the `__call__` method
    """

    def __enter__(self) -> "SplunkAODecorator":
        """
        Entry point for the context manager.

        Returns
        -------
        SplunkAODecorator
            The decorator instance for use in a with statement
        """
        # Nothing to do here since __call__ has already set up the context
        return self  # Allows `as splunk_ao` usage

    def __exit__(
        self, exc_type: BaseException | None, exc_value: BaseException | None, traceback: TracebackType | None
    ) -> None:
        """
        Exit point for the context manager.

        Flushes the current logger instance and restores the previous context state.

        Parameters
        ----------
        exc_type
            Exception type if an exception was raised in the context
        exc_value
            Exception value if an exception was raised in the context
        traceback
            Traceback if an exception was raised in the context
        """
        try:
            self.get_logger_instance(
                project=_project_context.get(),
                project_id=_project_id_context.get(),
                agent_stream=_agent_stream_context.get(),
                agent_stream_id=_agent_stream_id_context.get(),
                experiment_id=_experiment_id_context.get(),
            ).flush()
        finally:
            self._restore_context()

    def _restore_context(self) -> None:
        _project_context.set(_get_or_init_list(_project_stack).pop())
        _agent_stream_context.set(_get_or_init_list(_agent_stream_stack).pop())
        *previous_scopes, (project_id, agent_stream_id, simulation_scope) = _routing_scope_stack.get()
        _routing_scope_stack.set(tuple(previous_scopes))
        _project_id_context.set(project_id)
        _agent_stream_id_context.set(agent_stream_id)
        _experiment_id_context.set(_get_or_init_list(_experiment_id_stack).pop())
        _trace_context.set(_get_or_init_list(_trace_stack).pop())
        _mode_context.set(_get_or_init_list(_mode_stack).pop())
        _span_stack_context.set(_get_or_init_list(_span_stack_stack).pop())
        restored_selection = _get_or_init_list(_session_id_stack).pop()
        restore_session_selection(restored_selection)
        has_explicit_session, restored_session_id = explicit_session_id(restored_selection)
        simulation = _simulation_session_context.get()
        # Keep an inherited simulation ID out of cached loggers, including alternate destinations.
        restores_simulation = simulation is not None and restored_session_id == str(simulation.simulation_session_id)
        if has_explicit_session and not restores_simulation:
            try:
                restored_logger = SplunkAOLoggerSingleton().get_existing(
                    project=_project_context.get(),
                    project_id=project_id,
                    agent_stream=_agent_stream_context.get(),
                    agent_stream_id=agent_stream_id,
                    experiment_id=_experiment_id_context.get(),
                    mode=_mode_context.get(),
                )
            except Exception:
                _logger.debug("Could not resolve a cached logger while restoring session context", exc_info=True)
            else:
                if restored_logger is not None:
                    restored_logger._set_active_session_id(restored_session_id)

        # Restore the outer state before closing a simulation scope that may raise.
        if simulation_scope is not None:
            simulation_scope.close()

    def __call__(
        self,
        *,
        project: str | None = None,
        project_id: str | None = None,
        agent_stream: str | None = None,
        agent_stream_id: str | None = None,
        experiment_id: str | None = None,
        mode: str | None = None,
        session_id: str | None = None,
        include_in_simulation: bool = True,
    ) -> "SplunkAODecorator":
        """
        Call method to use the decorator as a context manager.

        This allows usage like:
        ```python
        with splunk_ao_context(project="my_project", agent_stream="my_stream"):
            # Code to be traced
        ```

        Parameters
        ----------
        project, project_id
            The project name or ID to use for this context.
        agent_stream, agent_stream_id
            The agent stream name or ID to use for this context.
        experiment_id
            The experiment ID to use for this context
        mode
            The logger mode
        session_id
            The session ID to use for this context. If omitted during a simulation, this context inherits the current
            conversation ID.
        include_in_simulation
            Set to false to use the configured destination and exclude this scope's spans from the simulation.

        Returns
        -------
        SplunkAODecorator
            The decorator instance for use in a with statement

        Raises
        ------
        ValueError
            If a destination supplies both a name and an ID.
        """
        if project and project_id:
            raise ValueError("Cannot configure both project name and ID from context.")
        if agent_stream and agent_stream_id:
            raise ValueError("Cannot configure both agent stream name and ID from context.")

        # Push current values onto the stacks
        _get_or_init_list(_project_stack).append(_project_context.get())
        _get_or_init_list(_agent_stream_stack).append(_agent_stream_context.get())
        simulation_scope = None
        if not include_in_simulation:
            simulation_scope = ExitStack()
            simulation_scope.enter_context(exclude_simulation_spans())
        routing_scope = (_project_id_context.get(), _agent_stream_id_context.get(), simulation_scope)
        _routing_scope_stack.set((*_routing_scope_stack.get(), routing_scope))
        _get_or_init_list(_experiment_id_stack).append(_experiment_id_context.get())
        _get_or_init_list(_trace_stack).append(_trace_context.get())
        _get_or_init_list(_mode_stack).append(_mode_context.get())
        _get_or_init_list(_span_stack_stack).append(_get_or_init_list(_span_stack_context).copy())
        _get_or_init_list(_session_id_stack).append(get_session_selection())

        # Reset trace context values
        _span_stack_context.set([])
        _trace_context.set(None)

        # Set request context values to defaults
        _project_context.set(None)
        _project_id_context.set(project_id)
        _agent_stream_context.set(None)
        _agent_stream_id_context.set(agent_stream_id)
        _experiment_id_context.set(None)
        _mode_context.set(_get_mode_or_default(None))
        simulation = _simulation_session_context.get()
        if (
            simulation is not None
            and is_simulation_excluded()
            and session_id is None
            and get_session_selection() == str(simulation.simulation_session_id)
        ):
            clear_session_context()
        elif simulation is None or session_id is not None:
            set_session_context(None)

        # Override with explicitly provided values
        if project is not None:
            _project_context.set(project)
        if agent_stream is not None:
            _agent_stream_context.set(agent_stream)
        if experiment_id is not None:
            _experiment_id_context.set(experiment_id)
        if mode is not None:
            _mode_context.set(_get_mode_or_default(mode))
        if session_id is not None:
            try:
                self.set_session(session_id)
            except BaseException:
                self._restore_context()
                raise

        return self

    #
    # Decorator methods
    #

    @overload
    def log(self, func: F) -> F: ...

    @overload
    def log(
        self,
        func: None = None,
        *,
        name: str | None = None,
        span_type: SPAN_TYPE | None = None,
        params: dict[str, str | Callable] | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]: ...

    def log(
        self,
        func: Callable[P, R] | None = None,
        *,
        name: str | None = None,
        span_type: SPAN_TYPE | None = None,
        params: dict[str, str | Callable] | None = None,
        dataset_record: DatasetRecord | None = None,
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """
        Main decorator function for logging function calls.

        This decorator can be used with or without arguments:
        - @log
        - @log(name="my_function", span_type="llm")

        Parameters
        ----------
        func
            The function to decorate (when used without parentheses)
        name
            Optional custom name for the span (defaults to function name)
        span_type
            Optional span type ("llm", "retriever", "tool", "workflow", "agent")
        params
            Optional parameter mapping for extracting specific values
        dataset_record
            Optional parameter for dataset values.  This is used by the local experiment module to set the dataset fields on the trace/spans and not generally provided for logging to log streams.

        Returns
        -------
        A decorated function that logs its execution
        """

        def decorator(func: Callable[P, R]) -> Callable[P, R]:
            if inspect.isasyncgenfunction(func):
                return cast(
                    Callable[P, R],
                    self._async_generator_log(
                        func, name=name, span_type=span_type, params=params, dataset_record=dataset_record
                    ),
                )
            if inspect.isgeneratorfunction(func):
                return cast(
                    Callable[P, R],
                    self._sync_generator_log(
                        func, name=name, span_type=span_type, params=params, dataset_record=dataset_record
                    ),
                )
            wrapped = (
                self._async_log(func, name=name, span_type=span_type, params=params, dataset_record=dataset_record)
                if asyncio.iscoroutinefunction(func)
                else self._sync_log(func, name=name, span_type=span_type, params=params, dataset_record=dataset_record)
            )
            return cast(Callable[P, R], wrapped)

        # If the decorator is called without arguments, return the decorator function itself.
        # This allows the decorator to be used with or without arguments.
        if func is None:
            return decorator
        return cast(Callable[[Callable[P, R]], Callable[P, R]], decorator(func))

    def _async_log(
        self,
        func: F,
        *,
        name: str | None,
        span_type: SPAN_TYPE | None,
        params: dict[str, str | Callable] | None = None,
        dataset_record: DatasetRecord | None = None,
    ) -> F:
        """
        Internal method to handle logging for async functions.

        Parameters
        ----------
        func
            The async function to decorate
        name
            Custom name for the span
        span_type
            Type of span to create
        params
            Parameter mapping for extracting specific values

        Returns
        -------
        Decorated async function that logs its execution
        """

        @wraps(func)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            # Copy the span stack to isolate parallel async tasks
            # This prevents concurrent tasks from interfering with each other's span stacks
            current_stack = _get_or_init_list(_span_stack_context)
            _span_stack_context.set(current_stack.copy())

            # TODO: Parallel nested workflows are not fully supported yet
            # The logger's _parent_stack needs to use ContextVar for proper isolation
            # Currently, parallel child workflows within a parent workflow will have corrupted trace structure

            span_params = self._prepare_input(
                func=func,
                name=name,
                span_type=span_type,
                params=params,
                is_method=self._is_method(func),
                func_args=args,
                func_kwargs=kwargs,
            )
            if span_params is None:
                return await func(*args, **kwargs)

            call_state = self._safe_prepare_call(span_type, span_params, dataset_record)

            try:
                result = await func(*args, **kwargs)
            except BaseException as exc:
                _logger.error("Error while executing function in async_wrapper", exc_info=True)
                if call_state is not None:
                    self._finalize_call(span_type, span_params, None, call_state, error=exc)
                raise

            if call_state is None:
                return result
            return self._finalize_call(span_type, span_params, result, call_state)

        return cast(F, async_wrapper)

    def _sync_log(
        self,
        func: F,
        *,
        name: str | None,
        span_type: SPAN_TYPE | None,
        params: dict[str, str | Callable] | None = None,
        dataset_record: DatasetRecord | None = None,
    ) -> F:
        """
        Internal method to handle logging for synchronous functions.

        Parameters
        ----------
        func
            The function to decorate
        name
            Custom name for the span
        span_type
            Type of span to create
        params
            Parameter mapping for extracting specific values

        Returns
        -------
            Decorated function that logs its execution
        """

        @wraps(func)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            span_params = self._prepare_input(
                func=func,
                name=name,
                span_type=span_type,
                params=params,
                is_method=self._is_method(func),
                func_args=args,
                func_kwargs=kwargs,
            )
            if span_params is None:
                return func(*args, **kwargs)

            call_state = self._safe_prepare_call(span_type, span_params, dataset_record)

            try:
                result = func(*args, **kwargs)
            except BaseException as exc:
                _logger.error("Error while executing function in sync_wrapper", exc_info=True)
                if call_state is not None:
                    self._finalize_call(span_type, span_params, None, call_state, error=exc)
                raise

            if call_state is None:
                return result
            return self._finalize_call(span_type, span_params, result, call_state)

        return cast(F, sync_wrapper)

    def _sync_generator_log(
        self,
        func: F,
        *,
        name: str | None,
        span_type: SPAN_TYPE | None,
        params: dict[str, str | Callable] | None = None,
        dataset_record: DatasetRecord | None = None,
    ) -> F:
        @wraps(func)
        def generator_wrapper(*args: Any, **kwargs: Any) -> Generator:
            span_params = self._prepare_input(
                func=func,
                name=name,
                span_type=span_type,
                params=params,
                is_method=self._is_method(func),
                func_args=args,
                func_kwargs=kwargs,
            )
            generator = func(*args, **kwargs)
            if span_params is None:
                return generator
            return self._wrap_sync_generator_result(span_type, span_params, generator, dataset_record=dataset_record)

        return cast(F, generator_wrapper)

    def _async_generator_log(
        self,
        func: F,
        *,
        name: str | None,
        span_type: SPAN_TYPE | None,
        params: dict[str, str | Callable] | None = None,
        dataset_record: DatasetRecord | None = None,
    ) -> F:
        @wraps(func)
        def async_generator_wrapper(*args: Any, **kwargs: Any) -> AsyncGenerator:
            span_params = self._prepare_input(
                func=func,
                name=name,
                span_type=span_type,
                params=params,
                is_method=self._is_method(func),
                func_args=args,
                func_kwargs=kwargs,
            )
            generator = func(*args, **kwargs)
            if span_params is None:
                return generator
            return self._wrap_async_generator_result(span_type, span_params, generator, dataset_record=dataset_record)

        return cast(F, async_generator_wrapper)

    @staticmethod
    def _is_method(func: Callable) -> bool:
        """
        Check if a callable is likely a class or instance method based on its signature.

        Parameters
        ----------
        func
            The function to check

        Returns
        -------
        bool
            True if 'cls' or 'self' is in the callable's parameters, False otherwise
        """
        return "self" in inspect.signature(func).parameters or "cls" in inspect.signature(func).parameters

    def _prepare_input(
        self,
        *,
        func: Callable,
        name: str | None,
        span_type: SPAN_TYPE | None,
        params: dict[str, str | Callable] | None = None,
        is_method: bool = False,
        func_args: tuple = (),
        func_kwargs: dict | None = None,
    ) -> dict[str, Any] | None:
        """
        Prepare the input parameters for logging.

        This method extracts and processes function arguments to create span parameters.

        Parameters
        ----------
        func
            The function being decorated
        name
            Name for the span
        span_type
            Type of span to create
        params
            Parameter mapping for extracting specific values
        is_method
            Whether the function is a method
        func_args
            Positional arguments passed to the function
        func_kwargs
            Keyword arguments passed to the function

        Returns
        -------
        Dictionary of parameters for the span, or None if preparation fails
        """
        if func_kwargs is None:
            func_kwargs = {}
        try:
            start_time = _get_timestamp()

            # Extract function args
            supplied: set[str] = set()
            input_ = self._merge_args_with_kwargs(
                func=func, is_method=is_method, func_args=func_args, func_kwargs=func_kwargs, supplied=supplied
            )

            # Process parameter mappings supplied by the user via `params`
            span_params = {}
            if params:
                for span_param, mapping in params.items():
                    if callable(mapping):
                        # If mapping is a function, call it with the merged args
                        span_params[span_param] = mapping(input_)
                    else:
                        # If mapping is a string, use it as a key to get value from merged args
                        if mapping in input_:
                            span_params[span_param] = input_[mapping]
                        else:
                            # If it's not in the merged args, use the mapping as the value
                            span_params[span_param] = mapping

            # Auto-map matching parameters if they exist in merged_args
            # This will fill in any missing span parameters based on the function signature
            if span_type:
                span_param_names = self._get_span_param_names(span_type)
                for param_name in span_param_names:
                    if param_name in input_ and param_name not in span_params:
                        span_params[param_name] = input_[param_name]
                        if param_name == "name" and param_name not in supplied:
                            span_params["_name_is_explicit"] = False

            if "name" not in span_params:
                span_params["name"] = name or func.__name__
                if not name:
                    span_params["_name_is_explicit"] = False

            span_params["input"] = input_

            input_serialized = serialize_to_str(span_params["input"])
            span_params["input_serialized"] = input_serialized
            span_params["input"] = json.loads(input_serialized)

            span_params["created_at"] = start_time

            return span_params
        except Exception as e:
            _logger.error(f"Failed to parse input params: {e}", exc_info=True)
            return None

    def _merge_args_with_kwargs(
        self, *, func: Callable, is_method: bool, func_args: tuple, func_kwargs: dict, supplied: set[str] | None = None
    ) -> dict[str, Any]:
        """
        Merge positional and keyword arguments into a single dictionary.

        Parameters
        ----------
        func
            The function being decorated
        is_method
            Whether the function is a method
        func_args
            Positional arguments passed to the function
        func_kwargs
            Keyword arguments passed to the function

        Returns
        -------
        Dictionary containing all arguments with their parameter names as keys
        """
        if supplied is not None:
            supplied.update(func_kwargs)
        try:
            # Get the actual function, handling wrapped functions
            actual_func = getattr(func, "__wrapped__", func)
            sig = inspect.signature(actual_func)

            # Create a dictionary of all parameters with their default values
            merged = {}
            for name, param in sig.parameters.items():
                if name not in ("self", "cls"):  # Skip self and cls
                    if param.default is not inspect.Parameter.empty:
                        merged[name] = param.default

            # Create dictionary of positional args
            param_names = [name for name in sig.parameters if name not in ("self", "cls")]
            for param_name, value in zip(param_names, func_args[1:] if is_method else func_args, strict=False):
                merged[param_name] = value
                if supplied is not None:
                    supplied.add(param_name)

            # Update with provided keyword arguments
            merged.update(func_kwargs)

            return merged
        except Exception as e:
            _logger.error(f"Error merging args and kwargs: {e}", exc_info=True)
            # Return just the kwargs if something goes wrong
            return func_kwargs

    def _get_span_param_names(self, span_type: SPAN_TYPE) -> list[str]:
        """
        Return the parameter names available for each span type.

        Parameters
        ----------
        span_type
            The type of span ("llm", "retriever", "tool", "workflow", "agent")

        Returns
        -------
        List of parameter names that can be used with the specified span type
        """
        common_params = ["name", "input", "metadata", "tags"]
        span_params = {
            "llm": [*common_params, "model", "temperature", "tools"],
            "retriever": common_params,
            "tool": [*common_params, "tool_call_id"],
            "workflow": common_params,
            "agent": [*common_params, "agent_type"],
        }
        return span_params.get(span_type, common_params)

    def _safe_prepare_call(
        self, span_type: SPAN_TYPE | None, span_params: dict[str, Any], dataset_record: DatasetRecord | None
    ) -> _CallState | None:
        """
        Safely prepare telemetry, returning None if initialization fails.

        This method wraps _prepare_call with exception handling to ensure that
        telemetry initialization errors do not crash user code. Any exception
        during preparation is logged as a warning and the method returns False,
        allowing the caller to skip finalization.

        Parameters
        ----------
        span_type
            Type of span to create
        span_params
            Parameters for the span
        dataset_record
            Optional dataset record for experiment context

        Returns
        -------
        _CallState | None
            Per-call ownership state when preparation succeeds.
        """
        scope = ExitStack() if span_type in (None, "workflow", "agent", "tool") else None
        try:
            if scope is not None:
                scope.enter_context(self._operation_execution_context())
            state = self._prepare_call(span_type, span_params, dataset_record)
            return replace(state, scope=scope) if scope is not None else state
        except Exception as e:
            if scope is not None:
                scope.close()
            if isinstance(e, ConfigurationError):
                _logger.error("Splunk AO logging initialization failed: %s", e, exc_info=True)
            else:
                _logger.warning("Splunk AO logging initialization failed, continuing without logging: %s", e)
            return None

    @contextmanager
    def _operation_execution_context(
        self, state: _CallState | None = None, execution: Context | None = None
    ) -> Generator[None, None, None]:
        """Activate an operation only while its function or generator step executes."""
        logger = state.logger if state is not None else self.get_logger_instance()
        caller = logger.current_parent()
        with ExitStack() as restore:
            token = otel_context.attach(otel_context.get_current())
            restore.callback(otel_context.detach, token)
            # Rebuilding operation context must not consume the caller's activation tokens.
            tracking_token = _otel_context_state.set(None)
            restore.callback(_otel_context_state.reset, tracking_token)
            trace_token = _trace_context.set(state.trace if state is not None else _trace_context.get())
            restore.callback(_trace_context.reset, trace_token)
            stack_token = _span_stack_context.set(list(_span_stack_context.get() or []))
            restore.callback(_span_stack_context.reset, stack_token)
            restore.callback(logger._set_current_parent, caller)
            if state is not None:
                parent = execution.run(logger.current_parent) if execution is not None else state.span
                logger._set_current_parent(parent)
                if execution is not None:
                    _span_stack_context.set(list(execution.get(_span_stack_context) or []))
                    token = otel_context.attach(execution.run(otel_context.get_current))
                    restore.callback(otel_context.detach, token)
                elif state.span is not None and not isinstance(state.span, ToolSpan):
                    _get_or_init_list(_span_stack_context).append(state.span)
            yield

    def _prepare_call(
        self, span_type: SPAN_TYPE | None, span_params: dict[str, Any], dataset_record: DatasetRecord | None
    ) -> _CallState:
        """
        Prepare the call for logging by setting up trace and span contexts.

        Parameters
        ----------
        span_type
            Type of span to create
        span_params
            Parameters for the span
        """
        client_instance = self.get_logger_instance()
        _logger.debug(f"client_instance {id(client_instance)} {client_instance}")

        input_ = span_params.get("input_serialized", "")
        name = span_params.get("name", "")

        existing_trace = _trace_context.get()
        current_parent = client_instance.current_parent()
        span_stack_depth = len(_get_or_init_list(_span_stack_context))

        if existing_trace and current_parent is None:
            existing_trace = None
            _trace_context.set(None)

        owns_trace = False
        set_trace_context = False
        if not existing_trace:
            if current_parent is not None:
                trace = current_parent
                while trace._parent is not None:
                    trace = trace._parent
                if not isinstance(trace, Trace):
                    raise RuntimeError("Active Splunk AO operation does not have a trace root")
            else:
                trace = client_instance._start_trace_envelope(
                    input=input_,
                    name=name,
                    metadata=span_params.get("metadata"),
                    tags=span_params.get("tags"),
                    # TODO: add dataset_row_id
                    dataset_input=dataset_record.input if dataset_record else None,
                    dataset_output=dataset_record.output if dataset_record else None,
                    dataset_metadata=dataset_record.metadata if dataset_record else None,
                )
                owns_trace = True
            if not isinstance(trace, Trace):
                raise RuntimeError("Unable to start a Splunk AO operation trace")
            _trace_context.set(trace)
            set_trace_context = True
        else:
            trace = existing_trace

        call_state = _CallState(
            logger=client_instance,
            trace=trace,
            owns_trace=owns_trace,
            set_trace_context=set_trace_context,
            span_stack_depth=span_stack_depth,
        )
        span = None
        try:
            if not span_type or span_type in ["workflow", "agent"]:
                created_at = span_params.get("created_at", _get_timestamp())
                if span_type == "agent":
                    agent_type = span_params.get("agent_type")
                    span = client_instance.add_agent_span(
                        input=input_,
                        name=name,
                        agent_type=agent_type,
                        created_at=created_at,
                        metadata=span_params.get("metadata"),
                        tags=span_params.get("tags"),
                    )
                else:
                    span = client_instance.add_workflow_span(
                        input=input_,
                        name=name,
                        created_at=created_at,
                        metadata=span_params.get("metadata"),
                        tags=span_params.get("tags"),
                    )
                if span is not None and span_params.get("_name_is_explicit") is False:
                    client_instance._set_otel_display_name(span, None)
                _get_or_init_list(_span_stack_context).append(span)
            elif span_type == "tool":
                # A tool must be active while its function runs so nested calls inherit it.
                valid_params = inspect.signature(client_instance.add_tool_span).parameters
                kwargs = {**span_params, "input": input_}
                span = client_instance.add_tool_span(
                    **{
                        key: value
                        for key, value in kwargs.items()
                        if key in valid_params and key not in {"output", "redacted_output"}
                    }
                )
                if span is None:
                    raise RuntimeError("Unable to start a Splunk AO tool span")
                client_instance._set_current_parent(span)
        except Exception:
            if owns_trace:
                self._conclude_owned_trace(call_state, "", 500)
            if set_trace_context and _trace_context.get() is trace:
                _trace_context.set(None)
            raise

        return replace(call_state, span=span) if span is not None else call_state

    def _get_input_from_func_args(
        self, *, is_method: bool = False, func_args: tuple = (), func_kwargs: dict | None = None
    ) -> Any:
        """
        Extract input from function arguments.

        Parameters
        ----------
        is_method
            Whether the function is a method
        func_args
            Positional arguments passed to the function
        func_kwargs
            Keyword arguments passed to the function

        Returns
        -------
        Serialized representation of the function arguments
        """
        # Remove implicitly passed "self" or "cls" argument for instance or class methods
        if func_kwargs is None:
            func_kwargs = {}
        logged_args = func_args[1:] if is_method else func_args
        raw_input = {"args": logged_args, "kwargs": func_kwargs}

        # Serialize and deserialize to ensure proper JSON serialization.
        return json.loads(json.dumps(raw_input, cls=EventSerializer))

    def _finalize_call(
        self,
        span_type: SPAN_TYPE | None,
        span_params: dict[str, Any],
        result: Any,
        call_state: _CallState,
        *,
        error: BaseException | None = None,
    ) -> Generator | AsyncGenerator | Any:
        """
        Finalize the call logging by handling the result appropriately.

        This method determines how to handle different types of results (normal values,
        generators, async generators) and logs them accordingly.

        Parameters
        ----------
        span_type
            Type of span
        span_params
            Parameters for the span
        result
            Result of the function call

        Returns
        -------
        The original result, possibly wrapped if it's a generator
        """
        if (inspect.isgenerator(result) or inspect.isasyncgen(result)) and call_state.scope is not None:
            # A factory has already executed; suspend its operation before returning to the consumer.
            call_state.scope.close()
        if inspect.isgenerator(result):
            return self._wrap_sync_generator_result(span_type, span_params, result, call_state=call_state)
        if inspect.isasyncgen(result):
            return self._wrap_async_generator_result(span_type, span_params, result, call_state=call_state)
        return self._complete_call(span_type, span_params, result, call_state, error=error)

    def _complete_call(
        self,
        span_type: SPAN_TYPE | None,
        span_params: dict[str, Any],
        result: Any,
        call_state: _CallState,
        *,
        error: BaseException | None = None,
    ) -> Any:
        final_params = span_params
        if error is not None:
            final_params = {**span_params}
            if final_params.get("status_code") is None:
                final_params["status_code"] = 500
            if final_params.get("output") is None:
                final_params["output"] = ""

        output = final_params.get("output")
        if output is None:
            output = result

        try:
            self._handle_call_result(span_type, final_params, result, logger=call_state.logger)
        finally:
            try:
                if call_state.owns_trace:
                    self._conclude_owned_trace(call_state, output, final_params.get("status_code"))
            except Exception:
                _logger.warning("Failed to conclude Splunk AO operation trace", exc_info=True)
            finally:
                stack = _get_or_init_list(_span_stack_context)
                if len(stack) > call_state.span_stack_depth:
                    _span_stack_context.set(stack[: call_state.span_stack_depth])
                if call_state.set_trace_context and _trace_context.get() is call_state.trace:
                    _trace_context.set(None)
                if call_state.scope is not None:
                    call_state.scope.close()

        return result

    def _conclude_owned_trace(self, call_state: _CallState, output: Any, status_code: int | None) -> None:
        current_parent = call_state.logger.current_parent()
        root = current_parent
        while root is not None and root._parent is not None:
            root = root._parent

        if root is not call_state.trace:
            return

        try:
            trace_output = self._serialize_output(output, None) if output is not None else None
        except Exception:
            trace_output = ""

        duration_ns = None
        if call_state.trace.created_at is not None:
            duration_ns = convert_time_delta_to_ns(_get_timestamp() - call_state.trace.created_at)

        call_state.logger.conclude(
            output=trace_output, duration_ns=duration_ns, status_code=status_code, conclude_all=True
        )

    def _serialize_output(self, output: Any, span_type: SPAN_TYPE | None) -> Any:
        """
        Serialize output value for logging.

        Parameters
        ----------
        output
            Output value to serialize
        span_type
            Type of span (determines serialization strategy)

        Returns
        -------
        Serialized output (string or JSON-serializable dict/list)
        """
        if isinstance(output, str):
            return output

        if is_content_block_list(output):
            return output

        # Check if this span type needs string serialization
        if (
            # an empty span_type means it's a workflow span
            not span_type
            # textual spans are spans with string-based input and output
            or is_textual_span_type(span_type)
            # llm spans don't accept list or tuple types as output
            or (span_type == "llm" and isinstance(output, list | tuple))
        ):
            return serialize_to_str(output)
        # Serialize and deserialize to ensure proper JSON serialization
        return json.loads(json.dumps(output, cls=EventSerializer))

    def _handle_call_result(
        self,
        span_type: SPAN_TYPE | None,
        span_params: dict[str, Any],
        result: Any,
        *,
        logger: SplunkAOLogger | None = None,
    ) -> Any:
        """
        Handle the result of a function call for logging.

        This method processes the result and creates the appropriate span or concludes
        the current span based on the span type.

        Parameters
        ----------
            span_type
                Type of span
            span_params
                Parameters for the span
            result
                Result of the function call

        Returns
        -------
        The original result
        """
        # Initialize logger before try block
        logger = logger or self.get_logger_instance()

        # Serialize output and redacted_output - set to None if serialization fails
        output = span_params.get("output")
        if output is None:
            output = result
        if output is None and span_type and not is_concludable_span_type(span_type):
            output = ""

        redacted_output = span_params.get("redacted_output")
        span_name = span_params.get("name", "unknown")

        try:
            # Serialize output and redacted_output
            if output is not None:
                output = self._serialize_output(output, span_type)
            if redacted_output is not None:
                redacted_output = self._serialize_output(redacted_output, span_type)

            stack = _get_or_init_list(_span_stack_context)

            created_at = span_params.get("created_at")
            created_at_ns = created_at.timestamp() * 1e9 if created_at else 0
            end_time_ns = round(_get_timestamp().timestamp() * 1e9)
            if created_at_ns:
                span_params["duration_ns"] = round(end_time_ns - created_at_ns)
            else:
                span_params["created_at"] = created_at
                span_params["duration_ns"] = 0

            # Decorated tools, workflows, and agents start before execution.
            if not span_type or is_concludable_span_type(span_type) or span_type == "tool":
                if span_type != "tool" and stack:
                    stack.pop()
                    _span_stack_context.set(stack)

                status_code = span_params.get("status_code")
                conclude_kwargs = {"redacted_output": redacted_output} if span_type == "tool" else {}
                logger.conclude(
                    output=output, duration_ns=span_params["duration_ns"], status_code=status_code, **conclude_kwargs
                )

            else:
                # LLM and retriever spans are added to the parent after execution.
                span_methods = {"llm": "add_llm_span", "retriever": "add_retriever_span"}

                if span_type in span_methods:
                    method_name = span_methods[span_type]
                    method = getattr(logger, method_name)

                    # Get the parameters the function accepts
                    sig = inspect.signature(method)
                    valid_params = sig.parameters.keys()

                    kwargs = {"output": output, **span_params}

                    if span_type != "llm":
                        kwargs["input"] = kwargs.get("input_serialized", "")

                    if span_type == "llm" and "model" not in kwargs:
                        # TODO: Allow a model to be parsed from the span_params
                        # This only affects direct @log(span_type="llm") calls, not OpenAI
                        kwargs["model"] = ""

                    # Filter out kwargs that aren't in the function's parameters
                    filtered_kwargs = {k: v for k, v in kwargs.items() if k in valid_params}

                    method(**filtered_kwargs)
        except Exception as e:
            _logger.error(f"Failed to create trace for span '{span_name}' (type: {span_type}): {e}", exc_info=True)

        return result

    def _wrap_sync_generator_result(
        self,
        span_type: SPAN_TYPE | None,
        span_params: dict[str, Any],
        generator: Generator,
        *,
        dataset_record: DatasetRecord | None = None,
        call_state: _CallState | None = None,
    ) -> Generator:
        """
        Wrap a synchronous generator to log its results.

        This method collects all items yielded by the generator and logs them
        as a single result when the generator is exhausted.

        Parameters
        ----------
        span_type
            Type of span
        span_params
            Parameters for the span
        generator
            The generator to wrap

        Returns
        -------
        A wrapped generator that yields the same items as the original
        """
        items = []
        state = call_state or self._safe_prepare_call(span_type, span_params, dataset_record)
        has_operation = state is not None and state.span is not None
        execution: Context | None = None
        if state is not None and state.scope is not None:
            state.scope.close()
        error: BaseException | None = None

        try:
            while True:
                with self._operation_execution_context(state, execution) if has_operation else nullcontext():
                    try:
                        item = next(generator)
                    except StopIteration:
                        break
                    if has_operation:
                        execution = copy_context()
                items.append(item)

                yield item
        except GeneratorExit:
            with self._operation_execution_context(state, execution) if has_operation else nullcontext():
                generator.close()
            raise
        except BaseException as exc:
            error = exc
            raise
        finally:
            output: Any = items

            if all(isinstance(item, str) for item in items):
                output = "".join(items)

            if state is not None:
                with self._operation_execution_context(state) if has_operation else nullcontext():
                    self._complete_call(span_type, span_params, output, state, error=error)

    async def _wrap_async_generator_result(
        self,
        span_type: SPAN_TYPE | None,
        span_params: dict[str, Any],
        generator: AsyncGenerator,
        *,
        dataset_record: DatasetRecord | None = None,
        call_state: _CallState | None = None,
    ) -> AsyncGenerator:
        """
        Wrap an asynchronous generator to log its results.

        This method collects all items yielded by the async generator and logs them
        as a single result when the generator is exhausted.

        Parameters
        ----------
        span_type
            Type of span
        span_params
            Parameters for the span
        generator
            The async generator to wrap

        Returns
        -------
        A wrapped async generator that yields the same items as the original
        """
        current_stack = _get_or_init_list(_span_stack_context)
        _span_stack_context.set(current_stack.copy())

        items = []
        state = call_state or self._safe_prepare_call(span_type, span_params, dataset_record)
        has_operation = state is not None and state.span is not None
        execution: Context | None = None
        if state is not None and state.scope is not None:
            state.scope.close()
        error: BaseException | None = None

        try:
            while True:
                with self._operation_execution_context(state, execution) if has_operation else nullcontext():
                    try:
                        item = await anext(generator)
                    except StopAsyncIteration:
                        break
                    if has_operation:
                        execution = copy_context()
                items.append(item)

                yield item
        except GeneratorExit:
            with self._operation_execution_context(state, execution) if has_operation else nullcontext():
                await generator.aclose()
            raise
        except BaseException as exc:
            error = exc
            raise
        finally:
            output: Any = items

            if all(isinstance(item, str) for item in items):
                output = "".join(items)

            if state is not None:
                with self._operation_execution_context(state) if has_operation else nullcontext():
                    self._complete_call(span_type, span_params, output, state, error=error)

    def get_logger_instance(
        self,
        project: str | None = None,
        project_id: str | None = None,
        agent_stream: str | None = None,
        agent_stream_id: str | None = None,
        experiment_id: str | None = None,
        mode: str | None = None,
        ingestion_hook: Callable | None = None,
    ) -> SplunkAOLogger:
        """
        Get the Splunk AO Logger instance for the current decorator context.

        Parameters
        ----------
        project
            Optional project name to use
        project_id
            Optional project ID to use
        agent_stream
            Optional agent stream name to use
        agent_stream_id
            Optional agent stream ID to use
        experiment_id
            Optional experiment ID to use
        mode
            Optional logger mode to use

        Returns
        -------
        SplunkAOLogger instance configured with the specified project and agent stream
        """
        session = _get_active_simulation_session()
        if session is not None and all(
            value is None
            for value in (project, project_id, agent_stream, agent_stream_id, experiment_id, ingestion_hook)
        ):
            project_id = str(session.project_id)
            agent_stream_id = str(session.agent_stream_id)

        if project is None and project_id is None:
            project, project_id = _project_context.get(), _project_id_context.get()
        if agent_stream is None and agent_stream_id is None:
            agent_stream, agent_stream_id = _agent_stream_context.get(), _agent_stream_id_context.get()

        kwargs = {
            "project": project,
            "project_id": project_id,
            "agent_stream": agent_stream,
            "agent_stream_id": agent_stream_id,
            "experiment_id": experiment_id or _experiment_id_context.get(),
            "mode": _get_mode_or_default(mode) if mode is not None else _mode_context.get(),
        }
        if ingestion_hook is not None:
            kwargs["ingestion_hook"] = ingestion_hook

        return SplunkAOLoggerSingleton().get(**kwargs)

    def get_current_project(self) -> str | None:
        """
        Retrieve the current project name from context.

        Returns
        -------
        str | None
            The current project context
        """
        return _project_context.get()

    def get_current_agent_stream(self) -> str | None:
        """
        Retrieve the current log stream name from context.

        Returns
        -------
        str | None
            The current log stream context
        """
        return _agent_stream_context.get()

    def get_current_span_stack(self) -> list[WorkflowSpan]:
        """
        Retrieve the current span stack from context.

        Returns
        -------
        List[WorkflowSpan]
            The current span stack
        """
        return _get_or_init_list(_span_stack_context)

    def get_current_trace(self) -> Trace | None:
        """
        Retrieve the current trace from context.

        Returns
        -------
        Trace | None
            The current trace
        """
        return _trace_context.get()

    def get_current_mode(self) -> LoggerModeType | None:
        """
        Retrieve the current mode from context.

        Returns
        -------
        Optional[LoggerModeType]
            The current mode context, or None if not initialized
        """
        return _mode_context.get()

    def flush(
        self,
        project: str | None = None,
        agent_stream: str | None = None,
        experiment_id: str | None = None,
        mode: str | None = None,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        """
        Upload all captured traces under a project and agent stream context to Splunk AO.

        If no project or agent stream is provided, then the currently initialized context is used.

        Parameters
        ----------
        project
            The project name. Defaults to None.
        agent_stream
            The agent stream name. Defaults to None.
        experiment_id
            The experiment ID. Defaults to None.
        mode
            The logger mode. Defaults to None.
        on_error
            Optional callback invoked with the exception when a flush error occurs. If None,
            a warning is logged instead. Defaults to None.
        """

        # Build a wrapper that logs via this module's logger (so callers can patch
        # "splunk_ao.decorator._logger") and then forwards to the user callback.
        def _on_flush_error(exc: Exception) -> None:
            if on_error is not None:
                _logger.debug(f"Splunk AO flush failed, continuing without flushing: {exc}")
                try:
                    on_error(exc)
                except Exception as cb_exc:
                    _logger.warning(f"Splunk AO flush on_error callback raised: {cb_exc}")
            else:
                _logger.warning(f"Splunk AO flush failed, continuing without flushing: {exc}")

        try:
            self.get_logger_instance(
                project=project, agent_stream=agent_stream, experiment_id=experiment_id, mode=mode
            ).flush(on_error=_on_flush_error)
        except Exception as e:
            _on_flush_error(e)

    def flush_all(self) -> None:
        """
        Upload all captured traces under all contexts to Splunk AO.

        This method flushes all traces regardless of project or log stream.
        """
        SplunkAOLoggerSingleton().flush_all()

    def reset(self) -> None:
        """
        Reset the entire context, which also deletes all traces that haven't been flushed.

        This method clears all context variables and resets the logger singleton.
        """
        SplunkAOLoggerSingleton().reset(
            project=_project_context.get(),
            project_id=_project_id_context.get(),
            agent_stream=_agent_stream_context.get(),
            agent_stream_id=_agent_stream_id_context.get(),
            experiment_id=_experiment_id_context.get(),
        )
        # Reset current context values
        _project_context.set(None)
        _project_id_context.set(None)
        _agent_stream_context.set(None)
        _agent_stream_id_context.set(None)
        _experiment_id_context.set(None)
        _mode_context.set(_get_mode_or_default(None))
        _span_stack_context.set([])
        _trace_context.set(None)
        set_session_context(None)
        # Clear all stacks
        _get_or_init_list(_project_stack).clear()
        _get_or_init_list(_agent_stream_stack).clear()
        _routing_scope_stack.set(())
        _get_or_init_list(_trace_stack).clear()
        _get_or_init_list(_experiment_id_stack).clear()
        _get_or_init_list(_mode_stack).clear()
        _get_or_init_list(_span_stack_stack).clear()
        _get_or_init_list(_session_id_stack).clear()

    def reset_trace_context(self) -> None:
        """Reset the trace context inside the decorator."""
        _span_stack_context.set([])
        _trace_context.set(None)

    def init(
        self,
        project: str | None = None,
        agent_stream: str | None = None,
        experiment_id: str | None = None,
        local_metrics: list[LocalMetricConfig] | None = None,
        mode: str | None = None,
    ) -> None:
        """
        Initialize the context with a project and agent stream. Optionally, it can also be used
        to start a trace.

        This method resets the existing active context with a new context with
        the specified project and agent stream.

        Parameters
        ----------
        project
            The project name. Defaults to None.
        agent_stream
            The agent stream name. Defaults to None.
        experiment_id
            The experiment id. Defaults to None.
        local_metrics
            Local metrics configs to run on the traces/spans before submitting them for ingestion.  Defaults to None.
        mode
            The logger mode.
        """
        SplunkAOLoggerSingleton().reset(project=project, agent_stream=agent_stream, experiment_id=experiment_id)
        logger_instance = SplunkAOLoggerSingleton().get(
            project=project,
            agent_stream=agent_stream,
            experiment_id=experiment_id,
            local_metrics=local_metrics,
            mode=mode,
        )
        # Reset the logger's parent tracking to ensure clean state
        # Each logger has its own ContextVar, so this resets only this instance
        logger_instance.reset_parent_tracking()

        _project_context.set(project)
        _project_id_context.set(None)
        _agent_stream_context.set(agent_stream)
        _agent_stream_id_context.set(None)
        _experiment_id_context.set(experiment_id)
        _mode_context.set(_get_mode_or_default(mode))
        _span_stack_context.set([])
        _trace_context.set(None)
        set_session_context(None)

    def start_session(
        self,
        name: str | None = None,
        previous_session_id: str | None = None,
        external_id: str | None = None,
        metadata: dict[str, str] | None = None,
    ) -> str:
        """
        Start a session in the active context logger instance.

        Parameters
        ----------
        name
            The name of the session. If not provided, a session name will be generated automatically.
        previous_session_id
            The id of the previous session. Defaults to None.
        external_id
            The external id of the session. Defaults to None.
        metadata
            User metadata for the session. Defaults to None.

        Returns
        -------
        str
            The id of the newly created session.
        """
        return self.get_logger_instance().start_session(
            name=name, previous_session_id=previous_session_id, external_id=external_id, metadata=metadata
        )

    def clear_session(self) -> None:
        """Clear the session in the active context logger instance."""
        self.get_logger_instance().clear_session()

    def set_session(self, session_id: str) -> None:
        """
        Set the session in the active context logger instance. This is useful when you want to continue logging to an existing session.

        Parameters
        ----------
        session_id
            The id of the session to set.
        """
        self.get_logger_instance().set_session(session_id)


splunk_ao_context = SplunkAODecorator()
log = splunk_ao_context.log
start_session = splunk_ao_context.start_session


@contextmanager
def splunk_ao_dataset_context(
    *,
    dataset_input: str | None = None,
    dataset_output: str | None = None,
    dataset_metadata: dict[str, str] | None = None,
) -> Generator[None, None, None]:
    """
    Context manager to set dataset/ground truth information for spans.

    Use this when working with third-party OTEL instrumentation (e.g., Microsoft Agent Framework,
    LangChain, etc.) where you don't have direct control over span creation but need to attach
    ground truth data for scorers that require reference output.

    Parameters
    ----------
    dataset_input : str, optional
        The expected input from your dataset (ground truth input).
    dataset_output : str, optional
        The expected output/ground truth for scoring (e.g., for BLEU, exact match scorers).
    dataset_metadata : dict[str, str], optional
        Additional metadata from your dataset.

    Examples
    --------
    >>> from splunk_ao.decorator import splunk_ao_dataset_context
    >>>
    >>> # Set ground truth for a single agent call
    >>> with splunk_ao_dataset_context(
    ...     dataset_input="What is the capital of France?",
    ...     dataset_output="Paris",
    ...     dataset_metadata={"source": "geography_quiz"}
    ... ):
    ...     response = await agent.run("What is the capital of France?")
    >>>
    >>> # Use with experiment datasets
    >>> for row in dataset:
    ...     with splunk_ao_dataset_context(
    ...         dataset_input=row["input"],
    ...         dataset_output=row["expected_output"],
    ...     ):
    ...         response = await agent.run(row["input"])
    """
    # Set new values and capture tokens for proper restoration
    token_input = _dataset_input_context.set(dataset_input)
    token_output = _dataset_output_context.set(dataset_output)
    token_metadata = _dataset_metadata_context.set(dataset_metadata)

    try:
        yield
    finally:
        # Reset to previous values using tokens (handles nested contexts correctly)
        _dataset_input_context.reset(token_input)
        _dataset_output_context.reset(token_output)
        _dataset_metadata_context.reset(token_metadata)
