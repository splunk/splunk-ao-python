"""Run scenario simulations against an agent.

A simulation run executes one scenario. Each session of the run plays one actor brief: the simulated actor sends
messages, the agent answers, and the API can simulate the agent's tool calls.

Each function has an ``async_`` variant with the same parameters. The functions use the same authentication as the
rest of the SDK. They validate inputs before they send a request, and they validate each response against the API
contract.

Examples
--------
>>> from splunk_ao import Message, MessageRole, simulations
>>> run = simulations.start_run(scenario_name="Refund request", project_name="my-project")
>>> for _ in range(run.actor_brief_count):
...     session = simulations.start_session(run)
...     messages: list[Message] = []
...     while True:
...         generated = simulations.generate_message(session, messages=messages)
...         messages.append(generated.message)
...         with simulations.session_context(session):
...             reply = my_agent.answer(generated.message.content)  # Your agent keeps its own state.
...         messages.append(Message(role=MessageRole.assistant, content=reply))
...         if generated.conversation_ended:
...             break
"""

import asyncio
import json
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Annotated, Any, NoReturn, TypeVar
from uuid import UUID

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, TypeAdapter, ValidationError, field_validator
from pydantic_core import PydanticCustomError

from galileo_core.helpers.api_client import ApiClient
from galileo_core.schemas.logging.llm import Message as CoreMessage
from splunk_ao.config import SplunkAOConfig, _register_reset_hook
from splunk_ao.decorator import splunk_ao_context
from splunk_ao.exceptions import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    InvalidResponseError,
    NotFoundError,
    RateLimitError,
    ServerError,
    SplunkAOAPIError,
)
from splunk_ao.resources.api.scenario_runs import (
    start_scenario_run_projects_project_id_scenarios_scenario_id_runs_post as _start_run_api,
)
from splunk_ao.resources.api.scenarios import query_scenarios_projects_project_id_scenarios_query_post as _query_api
from splunk_ao.resources.api.simulation_sessions import (
    generate_simulation_message_projects_project_id_scenarios_scenario_id_runs_run_id_sessions_session_id_messages_post as _generate_message_api,
)
from splunk_ao.resources.api.simulation_sessions import (
    simulate_tool_call_projects_project_id_scenarios_scenario_id_runs_run_id_sessions_session_id_tool_calls_post as _simulate_tool_call_api,
)
from splunk_ao.resources.api.simulation_sessions import (
    start_simulation_session_projects_project_id_scenarios_scenario_id_runs_run_id_sessions_post as _start_session_api,
)
from splunk_ao.resources.models.list_scenario_params import ListScenarioParams
from splunk_ao.resources.models.scenario_name_filter import ScenarioNameFilter
from splunk_ao.resources.models.scenario_name_filter_operator import ScenarioNameFilterOperator
from splunk_ao.resources.models.scenario_run_start_request import ScenarioRunStartRequest
from splunk_ao.resources.models.scenario_run_started_via import ScenarioRunStartedVia
from splunk_ao.resources.models.simulation_message_generate_request import SimulationMessageGenerateRequest
from splunk_ao.resources.models.simulation_tool_call_simulate_request import SimulationToolCallSimulateRequest
from splunk_ao.resources.models.simulation_tool_call_simulate_request_arguments import (
    SimulationToolCallSimulateRequestArguments,
)
from splunk_ao.resources.types import UNSET
from splunk_ao.schema.message import Message
from splunk_ao.schema.simulations import (
    BooleanToolResult,
    GeneratedMessage,
    NumberToolResult,
    ObjectToolResult,
    SimulatedToolResult,
    SimulationRun,
    SimulationSession,
    StartedVia,
    StringToolResult,
)
from splunk_ao.session_context import set_session_context
from splunk_ao.shared.exceptions import _resolve_project_identifiers
from splunk_ao.shared.project_resolver import _resolve_project
from splunk_ao.simulation_context import simulation_span_context

__all__ = [
    "NAME_CACHE_TTL_SECONDS",
    "SESSION_LOOKUP_RETRY_DELAYS_SECONDS",
    "BooleanToolResult",
    "GeneratedMessage",
    "NumberToolResult",
    "ObjectToolResult",
    "SimulatedToolResult",
    "SimulationRun",
    "SimulationSession",
    "StartedVia",
    "StringToolResult",
    "async_generate_message",
    "async_simulate_tool_call",
    "async_start_run",
    "async_start_session",
    "generate_message",
    "session_context",
    "simulate_tool_call",
    "start_run",
    "start_session",
]

logger = logging.getLogger(__name__)

NAME_CACHE_TTL_SECONDS: float = 300.0
"""How long a project or scenario name stays resolved to its ID, in seconds. Read at each lookup. 0 disables the
cache."""

SESSION_LOOKUP_RETRY_DELAYS_SECONDS: tuple[float, ...] = (0.25, 0.5, 1.0)
"""The waits, in seconds, before each retry when the API does not find a session yet. A new session can take a short
time to become visible. Read at each call. An empty tuple disables the retries."""

_NAME_CACHE_MAX_ENTRIES = 1024
# Request limits of the Client API. The API rejects a request that breaks a limit with HTTP 422, so the SDK checks
# each limit first. Keep each value in sync with the source that its comment names.
#
# openapi.yaml: maxLength of ScenarioResponse.name, ScenarioRunStartRequest.agent_version and
# SimulationToolCallSimulateRequest.tool_name. The API strips scenario and tool names before it checks them.
_MAX_NAME_LENGTH = 128
# openapi.yaml: maxItems of SimulationMessageGenerateRequest.messages.
_MAX_MESSAGES = 1000
# Not in openapi.yaml: the API limits SimulationMessageGenerateRequest.messages to 4 MiB as JSON.
_MAX_MESSAGES_BYTES = 4 * 1024 * 1024
# Not in openapi.yaml: the API limits SimulationToolCallSimulateRequest.arguments to 64 KiB as compact ASCII JSON.
_MAX_TOOL_ARGUMENTS_BYTES = 64 * 1024

# Size limits of the SDK's own error messages.
_MAX_DETAIL_LENGTH = 300
_MAX_REPORTED_VALIDATION_ERRORS = 10

# Error codes in the "standard_error" object of an API error body.
_FEATURE_DISABLED = 13510
_PROJECT_NOT_FOUND = 1006
_SCENARIO_NOT_FOUND = 13600
_BRIEF_NOT_FOUND = 13700
_RUN_NOT_FOUND = 13800
_SCENARIO_HAS_NO_BRIEFS = 13801
_BRIEF_NOT_IN_RUN = 13850
_SESSION_NOT_FOUND = 13851
_RUN_ENDED = 13852
_RUN_HAS_NO_BRIEFS = 13853
_RUN_ENDED_FOR_MESSAGES = 13854

# Route templates. Error messages use them, so the messages hold no request data.
_QUERY_SCENARIOS_ROUTE = "/projects/{project_id}/scenarios/query"
_START_RUN_ROUTE = "/projects/{project_id}/scenarios/{scenario_id}/runs"
_START_SESSION_ROUTE = f"{_START_RUN_ROUTE}/{{run_id}}/sessions"
_GENERATE_MESSAGE_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/messages"
_SIMULATE_TOOL_CALL_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/tool_calls"

_READ_SCENARIOS = "read scenarios"
_RUN_SIMULATIONS = "create simulation runs"

_MESSAGES_ADAPTER: TypeAdapter[list[CoreMessage]] = TypeAdapter(list[CoreMessage])


# --- Response contract -------------------------------------------------------------------------------------------


class _RunStartWire(SimulationRun):
    model_config = ConfigDict(extra="ignore")


class _SessionStartWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    simulation_session_id: UUID


class _GeneratedMessageWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    message: Message
    conversation_ended: StrictBool

    @field_validator("message", mode="before")
    @classmethod
    def _require_content(cls, value: Any) -> Any:
        # galileo-core turns null or missing content into "" when the message has tool calls. The contract requires
        # content, so check the raw value before galileo-core sees it.
        if isinstance(value, dict) and value.get("content") is None:
            raise PydanticCustomError("content_required", "The message content must not be null or missing.")
        return value


class _ScenarioWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    name: StrictStr


class _ScenarioQueryWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scenarios: list[_ScenarioWire]


# The public tool-result models forbid extra fields. These wire variants ignore fields that a newer API adds.
class _StringToolResultWire(StringToolResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _BooleanToolResultWire(BooleanToolResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _NumberToolResultWire(NumberToolResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _ObjectToolResultWire(ObjectToolResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


_TOOL_RESULT_ADAPTER: TypeAdapter[
    _StringToolResultWire | _BooleanToolResultWire | _NumberToolResultWire | _ObjectToolResultWire
] = TypeAdapter(
    Annotated[
        _StringToolResultWire | _BooleanToolResultWire | _NumberToolResultWire | _ObjectToolResultWire,
        Field(discriminator="return_type"),
    ]
)
_PUBLIC_TOOL_RESULTS: dict[str, type[SimulatedToolResult]] = {
    "string": StringToolResult,
    "boolean": BooleanToolResult,
    "number": NumberToolResult,
    "object": ObjectToolResult,
}


_WireModel = TypeVar("_WireModel", bound=BaseModel)


def _contract_violations(error: ValidationError) -> list[tuple[str, str]]:
    """Return ``(location, error_type)`` pairs. Never the input values, which can hold user content."""
    return [
        (".".join(str(part) for part in item["loc"]), item["type"])
        for item in error.errors(include_url=False, include_context=False, include_input=False)
    ]


def _parse(model: type[_WireModel], response: httpx.Response, route: str) -> _WireModel:
    try:
        return model.model_validate_json(response.content)
    except ValidationError as error:
        # "from None" drops the pydantic error, because its text holds the input values.
        raise InvalidResponseError(route, response.status_code, _contract_violations(error)) from None


# --- Name cache --------------------------------------------------------------------------------------------------

_CacheKey = tuple[str, ...]


def _now() -> float:
    return time.monotonic()


class _TTLCache:
    """A thread-safe LRU map from a name key to an ID. An entry expires ``NAME_CACHE_TTL_SECONDS`` after it is stored."""

    def __init__(self, max_entries: int) -> None:
        self._max_entries = max_entries
        self._entries: OrderedDict[_CacheKey, tuple[UUID, float]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: _CacheKey) -> UUID | None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            value, stored_at = entry
            if _now() - stored_at >= NAME_CACHE_TTL_SECONDS:
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return value

    def put(self, key: _CacheKey, value: UUID) -> None:
        # Register on first use, not at import, so that importing this module has no side effect.
        _register_reset_hook(_clear_name_caches)
        with self._lock:
            self._entries[key] = (value, _now())
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def discard(self, key: _CacheKey) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_project_ids = _TTLCache(_NAME_CACHE_MAX_ENTRIES)
_scenario_ids = _TTLCache(_NAME_CACHE_MAX_ENTRIES)


def _clear_name_caches() -> None:
    _project_ids.clear()
    _scenario_ids.clear()


@dataclass(frozen=True)
class _ResolvedId:
    """An ID, and the cache entry that it came from. ``cache_key`` is ``None`` unless the ID came from the cache."""

    value: UUID
    not_found_code: int
    cache: _TTLCache | None = None
    cache_key: _CacheKey | None = None

    def evict_if_stale(self, error_code: int | None) -> bool:
        if self.cache is None or self.cache_key is None or error_code != self.not_found_code:
            return False
        self.cache.discard(self.cache_key)
        return True


class _StaleNameCacheError(Exception):
    """A cached name resolved to an ID that the API no longer knows. The entry is already evicted."""


def _name_key(name: str) -> str:
    """Return the key that the API uses for scenario name uniqueness."""
    return name.strip().casefold()


def _host(client: ApiClient) -> str:
    return str(client.host)


# --- Input validation --------------------------------------------------------------------------------------------


def _parse_uuid(value: object, name: str) -> UUID:
    if isinstance(value, UUID):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = UUID(value.strip())
        except ValueError:
            raise ValueError(f"{name} must be a UUID; got {value!r}.") from None
    else:
        raise ValueError(f"{name} must be a UUID or a str; got {type(value).__name__}.")
    return parsed


def _require_instance(value: object, expected: type, name: str, description: str | None = None) -> None:
    # Takes "object", so that mypy does not treat the check of a typed argument as unreachable.
    if not isinstance(value, expected):
        raise ValueError(f"{name} must be {description or f'a {expected.__name__}'}; got {type(value).__name__}.")


def _check_name(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a str; got {type(value).__name__}.")
    stripped = value.strip()
    if not 1 <= len(stripped) <= _MAX_NAME_LENGTH:
        raise ValueError(f"{name} must have 1 to {_MAX_NAME_LENGTH} characters after whitespace is stripped.")
    return stripped


@dataclass(frozen=True)
class _RunTarget:
    """The validated inputs of ``start_run``. Exactly one of each ``*_id`` / ``*_name`` pair is set."""

    project_id: UUID | None
    project_name: str | None
    scenario_id: UUID | None
    scenario_name: str | None
    body: ScenarioRunStartRequest


def _run_target(
    *,
    scenario_name: str | None,
    scenario_id: UUID | str | None,
    project_name: str | None,
    project_id: UUID | str | None,
    agent_version: str | None,
    started_via: StartedVia | str,
) -> _RunTarget:
    if project_id is not None and project_name is not None:
        raise ValueError("Pass project_id or project_name, not both.")
    if (scenario_id is None) == (scenario_name is None):
        raise ValueError("Pass exactly one of scenario_id or scenario_name.")

    if project_id is not None:
        resolved_project_id: UUID | None = _parse_uuid(project_id, "project_id")
        resolved_project_name = None
    else:
        if project_name is not None:
            _require_instance(project_name, str, "project_name")
            # The project resolver treats a blank name as missing and falls back to the environment. Reject it, so
            # that an explicit blank name never selects another project.
            if not project_name.strip():
                raise ValueError("project_name must not be blank.")
        env_id, resolved_project_name = _resolve_project_identifiers(None, project_name)
        resolved_project_id = None if env_id is None else _parse_uuid(env_id, "SPLUNK_AO_PROJECT_ID")
        if resolved_project_id is None and resolved_project_name is None:
            raise ValueError(
                "No project specified. Pass project_name or project_id, or set SPLUNK_AO_PROJECT or "
                "SPLUNK_AO_PROJECT_ID."
            )

    if scenario_id is not None:
        resolved_scenario_id: UUID | None = _parse_uuid(scenario_id, "scenario_id")
        resolved_scenario_name = None
    else:
        resolved_scenario_id = None
        resolved_scenario_name = _check_name(scenario_name, "scenario_name")

    if agent_version is not None:
        _require_instance(agent_version, str, "agent_version")
        if not 1 <= len(agent_version) <= _MAX_NAME_LENGTH or not agent_version.strip():
            raise ValueError(f"agent_version must have 1 to {_MAX_NAME_LENGTH} characters and must not be blank.")

    body = ScenarioRunStartRequest(
        agent_version=UNSET if agent_version is None else agent_version,
        started_via=ScenarioRunStartedVia(StartedVia(started_via).value),
    )
    return _RunTarget(resolved_project_id, resolved_project_name, resolved_scenario_id, resolved_scenario_name, body)


def _message_payload(messages: Sequence[CoreMessage]) -> list[dict[str, Any]]:
    if isinstance(messages, str | bytes):
        raise ValueError("messages must be a sequence of Message objects; got a str or bytes.")
    _require_instance(messages, Sequence, "messages", "a sequence of Message objects")
    if len(messages) > _MAX_MESSAGES:
        raise ValueError(f"messages must have at most {_MAX_MESSAGES} items; got {len(messages)}.")
    validated: list[CoreMessage] = []
    for index, item in enumerate(messages):
        _require_instance(item, CoreMessage, f"messages[{index}]")
        try:
            # Re-validate as the API's message type. This also rejects subclasses with ingest-only content blocks.
            validated.append(CoreMessage.model_validate(item.model_dump(mode="json")))
        except ValidationError as error:
            details = "; ".join(f"{location}: {error_type}" for location, error_type in _contract_violations(error))
            raise ValueError(f"messages[{index}] is not a valid simulation message ({details}).") from None
    size_bytes = len(_MESSAGES_ADAPTER.dump_json(validated))
    if size_bytes > _MAX_MESSAGES_BYTES:
        raise ValueError(f"messages must be at most {_MAX_MESSAGES_BYTES} bytes as JSON; got {size_bytes} bytes.")
    return [message.model_dump(mode="json") for message in validated]


def _tool_call_body(tool_name: str, arguments: Mapping[str, Any] | None) -> SimulationToolCallSimulateRequest:
    name = _check_name(tool_name, "tool_name")
    if arguments is None:
        arguments = {}
    _require_instance(arguments, Mapping, "arguments", "a mapping (a JSON object)")
    if not all(isinstance(key, str) for key in arguments):
        raise ValueError("arguments must have str keys only.")
    try:
        # The API measures the size with these separators and the default ASCII escaping.
        encoded = json.dumps(dict(arguments), separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError(f"arguments must be JSON-serializable: {error}") from None
    size_bytes = len(encoded.encode())
    if size_bytes > _MAX_TOOL_ARGUMENTS_BYTES:
        raise ValueError(f"arguments must be at most {_MAX_TOOL_ARGUMENTS_BYTES} bytes as JSON; got {size_bytes}.")
    return SimulationToolCallSimulateRequest(
        tool_name=name, arguments=SimulationToolCallSimulateRequestArguments.from_dict(json.loads(encoded))
    )


# --- Error mapping -----------------------------------------------------------------------------------------------

_APIError = TypeVar("_APIError", bound=SplunkAOAPIError)


@dataclass(frozen=True)
class _ErrorBody:
    code: int | None = None
    detail: str | None = None
    validation_errors: tuple[tuple[str, str], ...] = ()


def _truncate(text: str) -> str:
    return text if len(text) <= _MAX_DETAIL_LENGTH else f"{text[:_MAX_DETAIL_LENGTH]}..."


def _error_body(response: httpx.Response) -> _ErrorBody:
    try:
        body = response.json()
    except ValueError:
        return _ErrorBody()
    if not isinstance(body, dict):
        return _ErrorBody()
    code = None
    standard_error = body.get("standard_error")
    if isinstance(standard_error, dict):
        raw_code = standard_error.get("error_code")
        if isinstance(raw_code, int) and not isinstance(raw_code, bool):
            code = raw_code
    detail = body.get("detail")
    if isinstance(detail, str):
        return _ErrorBody(code, _truncate(detail))
    if isinstance(detail, list):
        # A request validation error. Keep the location and message only: "input" can echo prompts.
        errors = []
        for item in detail[:_MAX_REPORTED_VALIDATION_ERRORS]:
            if not isinstance(item, dict):
                continue
            location = item.get("loc")
            message = item.get("msg")
            errors.append(
                (
                    ".".join(str(part) for part in location) if isinstance(location, list) else "",
                    _truncate(message) if isinstance(message, str) else "invalid value",
                )
            )
        return _ErrorBody(code, None, tuple(errors))
    return _ErrorBody(code)


def _api_error(cls: type[_APIError], status_code: int, content: bytes, message: str) -> _APIError:
    """Build an SDK API error whose text holds ``message`` and not the response body. ``content`` keeps the body."""
    return cls(status_code, content, message=message, include_response=False)


@dataclass(frozen=True)
class _ErrorContext:
    route: str
    permission: str
    project_id: UUID | None = None
    scenario_id: UUID | None = None
    run_id: UUID | None = None
    session_id: UUID | None = None


def _raise_api_error(response: httpx.Response, context: _ErrorContext) -> NoReturn:
    status = response.status_code
    content = response.content
    body = _error_body(response)
    code = body.code
    suffix = f": {body.detail}" if body.detail else "."

    if status == 400:
        raise _api_error(BadRequestError, status, content, f"The API rejected the request to {context.route}{suffix}")
    if status == 401:
        raise _api_error(
            AuthenticationError,
            status,
            content,
            "Authentication failed. Check SPLUNK_AO_API_KEY (standalone) or SPLUNK_AO_O11Y_TOKEN and "
            "SPLUNK_AO_O11Y_API_TOKEN (O11y Cloud).",
        )
    if status == 403:
        raise _api_error(
            ForbiddenError,
            status,
            content,
            f"Permission denied. Your credentials need permission to {context.permission} in project "
            f"{context.project_id}.",
        )
    if status == 404:
        if code == _FEATURE_DISABLED:
            message = "Simulations are not enabled for this organization."
        elif code == _PROJECT_NOT_FOUND:
            message = f"Project {context.project_id} was not found, or it is not a GenAI project."
        elif code == _SCENARIO_NOT_FOUND:
            message = f"Scenario {context.scenario_id} was not found in project {context.project_id}."
        elif code == _RUN_NOT_FOUND:
            message = f"Simulation run {context.run_id} was not found in scenario {context.scenario_id}."
        elif code == _SESSION_NOT_FOUND:
            message = f"Simulation session {context.session_id} was not found in run {context.run_id}."
        elif code == _BRIEF_NOT_FOUND and context.session_id is not None:
            message = (
                f"The actor brief of simulation session {context.session_id} is no longer in scenario "
                f"{context.scenario_id}. Start a new run."
            )
        else:
            message = f"The API did not find a resource for {context.route}{suffix}"
        raise _api_error(NotFoundError, status, content, message)
    if status == 409:
        if code in (_RUN_ENDED, _RUN_ENDED_FOR_MESSAGES):
            message = f"Simulation run {context.run_id} has ended. Start a new run."
        else:
            message = f"The request to {context.route} conflicts with the current state{suffix}"
        raise _api_error(ConflictError, status, content, message)
    if status == 422:
        if code == _SCENARIO_HAS_NO_BRIEFS:
            message = f"Scenario {context.scenario_id} has no actor briefs. Add one before you start a run."
        elif code == _RUN_HAS_NO_BRIEFS:
            message = (
                f"Simulation run {context.run_id} has no actor briefs. Add an actor brief to scenario "
                f"{context.scenario_id}, then start a new run."
            )
        elif code == _BRIEF_NOT_IN_RUN:
            message = f"The actor brief of this session is not part of simulation run {context.run_id}."
        elif body.validation_errors:
            details = "; ".join(f"{location}: {message}" for location, message in body.validation_errors)
            message = f"The API rejected the request to {context.route} ({details})."
        else:
            message = f"The API rejected the request to {context.route}{suffix}"
        raise _api_error(BadRequestError, status, content, message)
    if status == 429:
        raise _api_error(RateLimitError, status, content, "Rate limit exceeded. Wait before you retry.")
    if status >= 500:
        # Only a cataloged error, such as 504/7004 "Actor inference timed out.", adds its detail.
        reason = suffix if code is not None else "."
        raise _api_error(
            ServerError, status, content, f"The API failed to process the request to {context.route}{reason}"
        )
    raise _api_error(SplunkAOAPIError, status, content, f"The API returned an unexpected status for {context.route}.")


def _check_ok(response: httpx.Response, context: _ErrorContext) -> None:
    if response.status_code == 200:
        return
    if 200 <= response.status_code < 300:
        raise InvalidResponseError(context.route, response.status_code, reason="the API documents HTTP 200 only")
    _raise_api_error(response, context)


def _is_session_not_found(response: httpx.Response) -> bool:
    return response.status_code == 404 and _error_body(response).code == _SESSION_NOT_FOUND


def _raise_if_stale(response: httpx.Response, *ids: _ResolvedId) -> None:
    if response.status_code != 404:
        return
    code = _error_body(response).code
    # Evaluate every ID, so that each stale entry is evicted.
    evicted = [resolved for resolved in ids if resolved.evict_if_stale(code)]
    if evicted:
        raise _StaleNameCacheError


# --- Requests and responses --------------------------------------------------------------------------------------


def _api_client() -> ApiClient:
    return SplunkAOConfig.get().api_client


def _log_cache_lookup(kind: str, cached: UUID | None, extra: dict[str, str]) -> None:
    logger.debug("Simulation name cache %s for the %s name.", "miss" if cached is None else "hit", kind, extra=extra)


def _log_response(route: str, response: httpx.Response) -> None:
    logger.debug(
        "Simulation API request to %s returned HTTP %s.",
        route,
        response.status_code,
        extra={"route": route, "status_code": response.status_code},
    )


def _send(client: ApiClient, kwargs: dict[str, Any], route: str) -> httpx.Response:
    response = client.request(**kwargs)
    _log_response(route, response)
    return response


async def _async_send(client: ApiClient, kwargs: dict[str, Any], route: str) -> httpx.Response:
    response = await client.arequest(**kwargs)
    _log_response(route, response)
    return response


def _cached_project(client: ApiClient, target: _RunTarget, *, use_cache: bool) -> tuple[_ResolvedId | None, _CacheKey]:
    if target.project_id is not None:
        return _ResolvedId(target.project_id, _PROJECT_NOT_FOUND), ()
    assert target.project_name is not None
    key = (_host(client), target.project_name)
    cached = _project_ids.get(key) if use_cache else None
    if use_cache:
        _log_cache_lookup("project", cached, {"project_name": target.project_name})
    if cached is None:
        return None, key
    return _ResolvedId(cached, _PROJECT_NOT_FOUND, _project_ids, key), key


def _store_project(key: _CacheKey, project_id: str) -> _ResolvedId:
    value = UUID(str(project_id))
    _project_ids.put(key, value)
    return _ResolvedId(value, _PROJECT_NOT_FOUND)


def _scenario_key(client: ApiClient, project_id: UUID, name: str) -> _CacheKey:
    return (_host(client), str(project_id), _name_key(name))


def _cached_scenario(
    client: ApiClient, target: _RunTarget, project: _ResolvedId, *, use_cache: bool
) -> tuple[_ResolvedId | None, _CacheKey]:
    if target.scenario_id is not None:
        return _ResolvedId(target.scenario_id, _SCENARIO_NOT_FOUND), ()
    assert target.scenario_name is not None
    key = _scenario_key(client, project.value, target.scenario_name)
    cached = _scenario_ids.get(key) if use_cache else None
    if use_cache:
        _log_cache_lookup("scenario", cached, {"project_id": str(project.value), "scenario_name": target.scenario_name})
    if cached is None:
        return None, key
    return _ResolvedId(cached, _SCENARIO_NOT_FOUND, _scenario_ids, key), key


def _query_kwargs(project_id: UUID, name: str) -> dict[str, Any]:
    name_filter = ScenarioNameFilter(operator=ScenarioNameFilterOperator.EQ, value=name, case_sensitive=False)
    # limit=2 is enough to detect a duplicate name.
    return _query_api._get_kwargs(
        str(project_id), body=ListScenarioParams(filters=[name_filter]), starting_token=0, limit=2
    )


def _scenario_from_query(response: httpx.Response, project_id: UUID, name: str, key: _CacheKey) -> _ResolvedId:
    _check_ok(response, _ErrorContext(_QUERY_SCENARIOS_ROUTE, _READ_SCENARIOS, project_id=project_id))
    wire = _parse(_ScenarioQueryWire, response, _QUERY_SCENARIOS_ROUTE)
    if any(_name_key(scenario.name) != _name_key(name) for scenario in wire.scenarios):
        raise InvalidResponseError(
            _QUERY_SCENARIOS_ROUTE, response.status_code, reason="the name filter returned a scenario with another name"
        )
    if not wire.scenarios:
        raise NotFoundError(f'Scenario "{name}" was not found in project {project_id}.')
    if len(wire.scenarios) > 1:
        raise InvalidResponseError(
            _QUERY_SCENARIOS_ROUTE, response.status_code, reason="more than one scenario has this name"
        )
    value = wire.scenarios[0].id
    _scenario_ids.put(key, value)
    return _ResolvedId(value, _SCENARIO_NOT_FOUND)


def _start_run_kwargs(project: _ResolvedId, scenario: _ResolvedId, target: _RunTarget) -> dict[str, Any]:
    return _start_run_api._get_kwargs(str(project.value), str(scenario.value), body=target.body)


def _run_from_response(response: httpx.Response, project: _ResolvedId, scenario: _ResolvedId) -> SimulationRun:
    _check_ok(
        response,
        _ErrorContext(_START_RUN_ROUTE, _RUN_SIMULATIONS, project_id=project.value, scenario_id=scenario.value),
    )
    wire = _parse(_RunStartWire, response, _START_RUN_ROUTE)
    if (wire.project_id, wire.scenario_id) != (project.value, scenario.value):
        raise InvalidResponseError(
            _START_RUN_ROUTE,
            response.status_code,
            reason="the response project or scenario ID does not match the request",
        )
    return SimulationRun(
        project_id=wire.project_id,
        scenario_id=wire.scenario_id,
        simulation_run_id=wire.simulation_run_id,
        actor_brief_count=wire.actor_brief_count,
        project_name=wire.project_name,
        scenario_name=wire.scenario_name,
        agent_stream_id=wire.agent_stream_id,
        agent_stream_name=wire.agent_stream_name,
    )


def _start_session_kwargs(run: SimulationRun) -> dict[str, Any]:
    _require_instance(run, SimulationRun, "run")
    return _start_session_api._get_kwargs(str(run.project_id), str(run.scenario_id), run.simulation_run_id)


def _session_from_response(response: httpx.Response, run: SimulationRun) -> SimulationSession:
    _check_ok(
        response,
        _ErrorContext(
            _START_SESSION_ROUTE,
            _RUN_SIMULATIONS,
            project_id=run.project_id,
            scenario_id=run.scenario_id,
            run_id=run.simulation_run_id,
        ),
    )
    wire = _parse(_SessionStartWire, response, _START_SESSION_ROUTE)
    return SimulationSession(
        project_id=run.project_id,
        scenario_id=run.scenario_id,
        simulation_run_id=run.simulation_run_id,
        simulation_session_id=wire.simulation_session_id,
        project_name=run.project_name,
        scenario_name=run.scenario_name,
        agent_stream_id=run.agent_stream_id,
        agent_stream_name=run.agent_stream_name,
    )


def _session_context(route: str, session: SimulationSession) -> _ErrorContext:
    return _ErrorContext(
        route,
        _RUN_SIMULATIONS,
        project_id=session.project_id,
        scenario_id=session.scenario_id,
        run_id=session.simulation_run_id,
        session_id=session.simulation_session_id,
    )


def _generate_message_kwargs(session: SimulationSession, messages: Sequence[CoreMessage]) -> dict[str, Any]:
    _require_instance(session, SimulationSession, "session")
    body = SimulationMessageGenerateRequest.from_dict({"messages": _message_payload(messages)})
    return _generate_message_api._get_kwargs(
        str(session.project_id),
        str(session.scenario_id),
        session.simulation_run_id,
        session.simulation_session_id,
        body=body,
    )


def _generated_message_from_response(response: httpx.Response, session: SimulationSession) -> GeneratedMessage:
    _check_ok(response, _session_context(_GENERATE_MESSAGE_ROUTE, session))
    wire = _parse(_GeneratedMessageWire, response, _GENERATE_MESSAGE_ROUTE)
    if not wire.conversation_ended and wire.message.content in ("", []):
        raise InvalidResponseError(
            _GENERATE_MESSAGE_ROUTE,
            response.status_code,
            reason="the message has no content, and the conversation has not ended",
        )
    return GeneratedMessage(message=wire.message, conversation_ended=wire.conversation_ended)


def _simulate_tool_call_kwargs(
    session: SimulationSession, tool_name: str, arguments: Mapping[str, Any] | None
) -> dict[str, Any]:
    _require_instance(session, SimulationSession, "session")
    return _simulate_tool_call_api._get_kwargs(
        str(session.project_id),
        str(session.scenario_id),
        session.simulation_run_id,
        session.simulation_session_id,
        body=_tool_call_body(tool_name, arguments),
    )


def _tool_result_from_response(response: httpx.Response, session: SimulationSession) -> SimulatedToolResult:
    _check_ok(response, _session_context(_SIMULATE_TOOL_CALL_ROUTE, session))
    try:
        wire = _TOOL_RESULT_ADAPTER.validate_json(response.content)
    except ValidationError as error:
        raise InvalidResponseError(
            _SIMULATE_TOOL_CALL_ROUTE, response.status_code, _contract_violations(error)
        ) from None
    # Return the public model, which forbids extra fields, not the wire variant.
    return _PUBLIC_TOOL_RESULTS[wire.return_type].model_validate(wire.model_dump())


def _log_session_retry(route: str, attempt: int, attempts: int, delay_seconds: float) -> None:
    logger.debug(
        "The simulation session is not visible yet. Retry %s of %s for %s after %s seconds.",
        attempt,
        attempts,
        route,
        delay_seconds,
        extra={"route": route, "attempt": attempt},
    )


def _send_with_session_retry(client: ApiClient, kwargs: dict[str, Any], route: str) -> httpx.Response:
    delays_seconds = SESSION_LOOKUP_RETRY_DELAYS_SECONDS
    response = _send(client, kwargs, route)
    for attempt, delay_seconds in enumerate(delays_seconds, start=1):
        if not _is_session_not_found(response):
            break
        _log_session_retry(route, attempt, len(delays_seconds), delay_seconds)
        time.sleep(delay_seconds)
        response = _send(client, kwargs, route)
    return response


async def _async_send_with_session_retry(client: ApiClient, kwargs: dict[str, Any], route: str) -> httpx.Response:
    delays_seconds = SESSION_LOOKUP_RETRY_DELAYS_SECONDS
    response = await _async_send(client, kwargs, route)
    for attempt, delay_seconds in enumerate(delays_seconds, start=1):
        if not _is_session_not_found(response):
            break
        _log_session_retry(route, attempt, len(delays_seconds), delay_seconds)
        await asyncio.sleep(delay_seconds)
        response = await _async_send(client, kwargs, route)
    return response


# --- start_run -----------------------------------------------------------------------------------------------------


def _start_run_once(client: ApiClient, target: _RunTarget, *, use_cache: bool) -> SimulationRun:
    project, project_key = _cached_project(client, target, use_cache=use_cache)
    if project is None:
        assert target.project_name is not None
        project = _store_project(project_key, _resolve_project(None, target.project_name).id)

    scenario, scenario_key = _cached_scenario(client, target, project, use_cache=use_cache)
    if scenario is None:
        assert target.scenario_name is not None
        response = _send(client, _query_kwargs(project.value, target.scenario_name), _QUERY_SCENARIOS_ROUTE)
        _raise_if_stale(response, project)
        scenario = _scenario_from_query(response, project.value, target.scenario_name, scenario_key)

    response = _send(client, _start_run_kwargs(project, scenario, target), _START_RUN_ROUTE)
    _raise_if_stale(response, project, scenario)
    return _run_from_response(response, project, scenario)


async def _async_start_run_once(client: ApiClient, target: _RunTarget, *, use_cache: bool) -> SimulationRun:
    project, project_key = _cached_project(client, target, use_cache=use_cache)
    if project is None:
        assert target.project_name is not None
        record = await asyncio.to_thread(_resolve_project, None, target.project_name)
        project = _store_project(project_key, record.id)

    scenario, scenario_key = _cached_scenario(client, target, project, use_cache=use_cache)
    if scenario is None:
        assert target.scenario_name is not None
        response = await _async_send(client, _query_kwargs(project.value, target.scenario_name), _QUERY_SCENARIOS_ROUTE)
        _raise_if_stale(response, project)
        scenario = _scenario_from_query(response, project.value, target.scenario_name, scenario_key)

    response = await _async_send(client, _start_run_kwargs(project, scenario, target), _START_RUN_ROUTE)
    _raise_if_stale(response, project, scenario)
    return _run_from_response(response, project, scenario)


def start_run(
    *,
    scenario_name: str | None = None,
    scenario_id: UUID | str | None = None,
    project_name: str | None = None,
    project_id: UUID | str | None = None,
    agent_version: str | None = None,
    started_via: StartedVia | str = StartedVia.LOCAL,
) -> SimulationRun:
    """Start a simulation run of a scenario.

    Project and scenario names resolve to IDs. The SDK caches each resolved name in memory for
    ``NAME_CACHE_TTL_SECONDS``. When the API does not find a cached ID, the SDK evicts it, resolves the name again and
    retries once.

    Parameters
    ----------
    scenario_name : str, optional
        The scenario name. The match ignores case and surrounding whitespace. Pass this or ``scenario_id``.
    scenario_id : UUID or str, optional
        The scenario ID. Pass this or ``scenario_name``.
    project_name : str, optional
        The project name. Do not pass it with ``project_id``.
    project_id : UUID or str, optional
        The project ID. When you pass neither project argument, the SDK uses ``SPLUNK_AO_PROJECT_ID`` or
        ``SPLUNK_AO_PROJECT``. Like the other resource APIs, it does not read the project of an active
        ``splunk_ao_context``.
    agent_version : str, optional
        The version of the agent under test, 1 to 128 characters.
    started_via : StartedVia or str, optional
        Where the run was started from. The default is ``StartedVia.LOCAL``.

    Returns
    -------
    SimulationRun
        The started run. Pass it to :func:`start_session`.

    Raises
    ------
    ValueError
        If an argument is missing, has the wrong type, conflicts with another argument, or has an invalid value.
        The SDK sends no request.
    NotFoundError
        If the project or the scenario does not exist, or simulations are not enabled.
    BadRequestError
        If the scenario has no actor briefs, or the API rejects the request.
    ForbiddenError
        If your credentials cannot create simulation runs in the project.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    target = _run_target(
        scenario_name=scenario_name,
        scenario_id=scenario_id,
        project_name=project_name,
        project_id=project_id,
        agent_version=agent_version,
        started_via=started_via,
    )
    client = _api_client()
    try:
        return _start_run_once(client, target, use_cache=True)
    except _StaleNameCacheError:
        return _start_run_once(client, target, use_cache=False)


async def async_start_run(
    *,
    scenario_name: str | None = None,
    scenario_id: UUID | str | None = None,
    project_name: str | None = None,
    project_id: UUID | str | None = None,
    agent_version: str | None = None,
    started_via: StartedVia | str = StartedVia.LOCAL,
) -> SimulationRun:
    """Start a simulation run of a scenario. The async variant of :func:`start_run`.

    Parameters
    ----------
    scenario_name : str, optional
        The scenario name. The match ignores case and surrounding whitespace. Pass this or ``scenario_id``.
    scenario_id : UUID or str, optional
        The scenario ID. Pass this or ``scenario_name``.
    project_name : str, optional
        The project name. Do not pass it with ``project_id``.
    project_id : UUID or str, optional
        The project ID. When you pass neither project argument, the SDK uses ``SPLUNK_AO_PROJECT_ID`` or
        ``SPLUNK_AO_PROJECT``.
    agent_version : str, optional
        The version of the agent under test, 1 to 128 characters.
    started_via : StartedVia or str, optional
        Where the run was started from. The default is ``StartedVia.LOCAL``.

    Returns
    -------
    SimulationRun
        The started run. Pass it to :func:`async_start_session`.

    Raises
    ------
    ValueError
        If an argument is missing, has the wrong type, conflicts with another argument, or has an invalid value.
        The SDK sends no request.
    NotFoundError
        If the project or the scenario does not exist, or simulations are not enabled.
    BadRequestError
        If the scenario has no actor briefs, or the API rejects the request.
    ForbiddenError
        If your credentials cannot create simulation runs in the project.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    target = _run_target(
        scenario_name=scenario_name,
        scenario_id=scenario_id,
        project_name=project_name,
        project_id=project_id,
        agent_version=agent_version,
        started_via=started_via,
    )
    client = _api_client()
    try:
        return await _async_start_run_once(client, target, use_cache=True)
    except _StaleNameCacheError:
        return await _async_start_run_once(client, target, use_cache=False)


# --- Sessions ----------------------------------------------------------------------------------------------------


@contextmanager
def session_context(session: SimulationSession, /) -> Iterator[None]:
    """Route the agent's SDK telemetry to the scenario's agent stream for one session.

    Use ``with`` around your agent call in synchronous or asynchronous code. The context selects the project,
    stream, and session. The SDK logger and Splunk AO span processor add the simulation run and scenario IDs
    to spans started in the block. The previous logging context is restored on exit.

    Parameters
    ----------
    session : SimulationSession
        The session returned by :func:`start_session` or :func:`async_start_session`.
    """
    _require_instance(session, SimulationSession, "session")
    with (
        splunk_ao_context(project=session.project_name, agent_stream=session.agent_stream_name),
        simulation_span_context(session.simulation_run_id, session.scenario_id),
    ):
        # Keep the session on this execution context. The shared logger can outlive the simulation.
        set_session_context(str(session.simulation_session_id))
        yield


def start_session(run: SimulationRun, /) -> SimulationSession:
    """Start the next session of a simulation run. Each session plays one actor brief of the run.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`start_run` returned.

    Returns
    -------
    SimulationSession
        The started session. Pass it to :func:`generate_message` and :func:`simulate_tool_call`.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``. The SDK sends no request.
    NotFoundError
        If the run does not exist.
    ConflictError
        If the run has ended.
    BadRequestError
        If the run has no actor briefs, or the API rejects the request.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _start_session_kwargs(run)
    response = _send(_api_client(), kwargs, _START_SESSION_ROUTE)
    return _session_from_response(response, run)


async def async_start_session(run: SimulationRun, /) -> SimulationSession:
    """Start the next session of a simulation run. The async variant of :func:`start_session`.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`async_start_run` returned.

    Returns
    -------
    SimulationSession
        The started session. Pass it to :func:`async_generate_message` and :func:`async_simulate_tool_call`.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``. The SDK sends no request.
    NotFoundError
        If the run does not exist.
    ConflictError
        If the run has ended.
    BadRequestError
        If the run has no actor briefs, or the API rejects the request.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _start_session_kwargs(run)
    response = await _async_send(_api_client(), kwargs, _START_SESSION_ROUTE)
    return _session_from_response(response, run)


def generate_message(session: SimulationSession, /, *, messages: Sequence[CoreMessage]) -> GeneratedMessage:
    """Generate the simulated actor's next message.

    A new session can take a short time to become visible. When the API does not find the session, the SDK retries
    after each delay in ``SESSION_LOOKUP_RETRY_DELAYS_SECONDS``.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    messages : Sequence[Message]
        The conversation so far, oldest first. Pass an empty list for the first message. At most 1000 messages, and
        at most 4 MiB as JSON.

    Returns
    -------
    GeneratedMessage
        The actor's message, and whether the actor ended the conversation.

    Raises
    ------
    ValueError
        If ``session`` or an item of ``messages`` has the wrong type, ``messages`` is too large, or a message has
        content that the API does not accept. The SDK sends no request.
    NotFoundError
        If the session, the run or the actor brief of the session does not exist.
    ConflictError
        If the run has ended.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _generate_message_kwargs(session, messages)
    response = _send_with_session_retry(_api_client(), kwargs, _GENERATE_MESSAGE_ROUTE)
    return _generated_message_from_response(response, session)


async def async_generate_message(session: SimulationSession, /, *, messages: Sequence[CoreMessage]) -> GeneratedMessage:
    """Generate the simulated actor's next message. The async variant of :func:`generate_message`.

    When the API does not find the session, the SDK retries after each delay in
    ``SESSION_LOOKUP_RETRY_DELAYS_SECONDS``.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    messages : Sequence[Message]
        The conversation so far, oldest first. Pass an empty list for the first message. At most 1000 messages, and
        at most 4 MiB as JSON.

    Returns
    -------
    GeneratedMessage
        The actor's message, and whether the actor ended the conversation.

    Raises
    ------
    ValueError
        If ``session`` or an item of ``messages`` has the wrong type, ``messages`` is too large, or a message has
        content that the API does not accept. The SDK sends no request.
    NotFoundError
        If the session, the run or the actor brief of the session does not exist.
    ConflictError
        If the run has ended.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _generate_message_kwargs(session, messages)
    response = await _async_send_with_session_retry(_api_client(), kwargs, _GENERATE_MESSAGE_ROUTE)
    return _generated_message_from_response(response, session)


def simulate_tool_call(
    session: SimulationSession, /, *, tool_name: str, arguments: Mapping[str, Any] | None = None
) -> SimulatedToolResult:
    """Simulate the output of a tool call that the agent makes in a session.

    The SDK retries when the API does not find the session, as :func:`generate_message` does.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    tool_name : str
        The name of a simulated tool of the scenario, 1 to 128 characters after whitespace is stripped.
    arguments : Mapping[str, Any], optional
        The tool call arguments, as a JSON object of at most 64 KiB. The default is an empty object.

    Returns
    -------
    SimulatedToolResult
        A ``StringToolResult``, ``BooleanToolResult``, ``NumberToolResult`` or ``ObjectToolResult``.

    Raises
    ------
    ValueError
        If ``session``, ``tool_name`` or ``arguments`` has the wrong type or an invalid value. The SDK sends no
        request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the run has ended.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _simulate_tool_call_kwargs(session, tool_name, arguments)
    response = _send_with_session_retry(_api_client(), kwargs, _SIMULATE_TOOL_CALL_ROUTE)
    return _tool_result_from_response(response, session)


async def async_simulate_tool_call(
    session: SimulationSession, /, *, tool_name: str, arguments: Mapping[str, Any] | None = None
) -> SimulatedToolResult:
    """Simulate the output of a tool call. The async variant of :func:`simulate_tool_call`.

    The SDK retries when the API does not find the session, as :func:`async_generate_message` does.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    tool_name : str
        The name of a simulated tool of the scenario, 1 to 128 characters after whitespace is stripped.
    arguments : Mapping[str, Any], optional
        The tool call arguments, as a JSON object of at most 64 KiB. The default is an empty object.

    Returns
    -------
    SimulatedToolResult
        A ``StringToolResult``, ``BooleanToolResult``, ``NumberToolResult`` or ``ObjectToolResult``.

    Raises
    ------
    ValueError
        If ``session``, ``tool_name`` or ``arguments`` has the wrong type or an invalid value. The SDK sends no
        request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the run has ended.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _simulate_tool_call_kwargs(session, tool_name, arguments)
    response = await _async_send_with_session_retry(_api_client(), kwargs, _SIMULATE_TOOL_CALL_ROUTE)
    return _tool_result_from_response(response, session)
