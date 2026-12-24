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
>>> try:
...     for _ in range(run.actor_brief_count):
...         session = simulations.start_session(run)
...         messages: list[Message] = []
...         with simulations.session_context(session):
...             while True:
...                 generated = simulations.generate_message(session, messages=messages)
...                 if generated.conversation_ended and not generated.message.content:
...                     break  # The conversation used its last turn. There is no message to answer.
...                 messages.append(generated.message)
...                 reply = my_agent.answer(generated.message.content)  # Your agent keeps its own state.
...                 messages.append(Message(role=MessageRole.assistant, content=reply))
...                 if generated.conversation_ended:
...                     break
...         simulations.end_session(session)
... finally:
...     simulations.end_run(run)  # Also ends a session that an error left active.

If ``end_run()`` raises in the ``finally`` block, its error replaces the error that the loop raised. To keep the
loop's error, catch the ``end_run()`` error inside the ``finally`` block.

Each session also has a state: JSON objects in named collections, which the session's tools read and write. Pass
``initial_state`` to :func:`start_session` to start a session with documents. Then use :func:`list_state_documents`,
:func:`create_state_document`, :func:`get_state_document`, :func:`put_state_document`, :func:`patch_state_document`
and :func:`delete_state_document`. A write with ``if_version`` changes the document only while it has that version.

>>> from splunk_ao import PreconditionFailedError
>>> session = simulations.start_session(run, initial_state={"orders": {"A-7": {"status": "shipped"}}})
>>> order = simulations.get_state_document(session, collection="orders", key="A-7")
>>> try:
...     simulations.patch_state_document(
...         session, collection="orders", key="A-7", patch={"status": "refunded"}, if_version=order.version
...     )
... except PreconditionFailedError:
...     ...  # Another write changed the order after the read. Read it again, then retry.
"""

import asyncio
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Annotated, Any, NoReturn, TypeVar
from uuid import UUID

import httpx
from pydantic import (
    UUID4,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    TypeAdapter,
    ValidationError,
    field_validator,
)
from pydantic_core import PydanticCustomError

from galileo_core.helpers.api_client import ApiClient
from galileo_core.schemas.logging.llm import Message as CoreMessage
from splunk_ao.config import SplunkAOConfig, _ControlPlaneApiClient
from splunk_ao.decorator import _simulation_logging_context
from splunk_ao.exceptions import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    InvalidResponseError,
    NotFoundError,
    PreconditionFailedError,
    RateLimitError,
    ServerError,
    SplunkAOAPIError,
)
from splunk_ao.resources.api.projects import get_projects_projects_get as _list_projects_api
from splunk_ao.resources.api.simulation_runs import (
    end_simulation_run_projects_project_id_simulation_scenarios_scenario_id_runs_run_id_end_post as _end_run_api,
)
from splunk_ao.resources.api.simulation_runs import (
    start_simulation_run_projects_project_id_simulation_scenarios_scenario_id_runs_post as _start_run_api,
)
from splunk_ao.resources.api.simulation_scenarios import (
    query_simulation_scenarios_projects_project_id_simulation_scenarios_query_post as _query_api,
)
from splunk_ao.resources.api.simulation_session_state import (
    create_simulation_session_document as _create_state_document_api,
)
from splunk_ao.resources.api.simulation_session_state import (
    delete_simulation_session_document as _delete_state_document_api,
)
from splunk_ao.resources.api.simulation_session_state import get_simulation_session_document as _get_state_document_api
from splunk_ao.resources.api.simulation_session_state import (
    list_simulation_session_documents as _list_state_documents_api,
)
from splunk_ao.resources.api.simulation_session_state import (
    patch_simulation_session_document as _patch_state_document_api,
)
from splunk_ao.resources.api.simulation_session_state import put_simulation_session_document as _put_state_document_api
from splunk_ao.resources.api.simulation_sessions import (
    end_simulation_session_projects_project_id_simulation_scenarios_scenario_id_runs_run_id_sessions_session_id_end_post as _end_session_api,
)
from splunk_ao.resources.api.simulation_sessions import (
    generate_simulation_message_projects_project_id_simulation_scenarios_scenario_id_runs_run_id_sessions_session_id_messages_post as _generate_message_api,
)
from splunk_ao.resources.api.simulation_sessions import (
    simulate_tool_call_projects_project_id_simulation_scenarios_scenario_id_runs_run_id_sessions_session_id_tool_calls_post as _simulate_tool_call_api,
)
from splunk_ao.resources.api.simulation_sessions import (
    start_simulation_session_projects_project_id_simulation_scenarios_scenario_id_runs_run_id_sessions_post as _start_session_api,
)
from splunk_ao.resources.models.list_simulation_scenario_params import ListSimulationScenarioParams
from splunk_ao.resources.models.patch_simulation_session_document_patch import PatchSimulationSessionDocumentPatch
from splunk_ao.resources.models.project_type import ProjectType
from splunk_ao.resources.models.put_simulation_session_document_value import PutSimulationSessionDocumentValue
from splunk_ao.resources.models.simulation_message_generate_request import SimulationMessageGenerateRequest
from splunk_ao.resources.models.simulation_run_start_request import SimulationRunStartRequest
from splunk_ao.resources.models.simulation_run_started_via import SimulationRunStartedVia as _ApiSimulationRunStartedVia
from splunk_ao.resources.models.simulation_scenario_name_filter import SimulationScenarioNameFilter
from splunk_ao.resources.models.simulation_scenario_name_filter_operator import SimulationScenarioNameFilterOperator
from splunk_ao.resources.models.simulation_session_document_create_request import SimulationSessionDocumentCreateRequest
from splunk_ao.resources.models.simulation_session_document_create_request_value import (
    SimulationSessionDocumentCreateRequestValue,
)
from splunk_ao.resources.models.simulation_session_start_request import SimulationSessionStartRequest
from splunk_ao.resources.models.simulation_tool_call_request import SimulationToolCallRequest
from splunk_ao.resources.models.simulation_tool_call_request_arguments import SimulationToolCallRequestArguments
from splunk_ao.resources.types import UNSET, Unset
from splunk_ao.schema.message import Message
from splunk_ao.schema.simulations import (
    GeneratedMessage,
    SimulationRun,
    SimulationRunStartedVia,
    SimulationSession,
    SimulationSessionDocument,
    SimulationSessionDocumentPage,
    SimulationToolCallBooleanResult,
    SimulationToolCallNumberResult,
    SimulationToolCallObjectResult,
    SimulationToolCallResult,
    SimulationToolCallStringResult,
)
from splunk_ao.shared.exceptions import _project_not_found_error, _resolve_project_identifiers
from splunk_ao.simulation_context import simulation_span_context

__all__ = [
    "NAME_CACHE_TTL_SECONDS",
    "SESSION_LOOKUP_RETRY_DELAYS_SECONDS",
    "GeneratedMessage",
    "SimulationRun",
    "SimulationRunStartedVia",
    "SimulationSession",
    "SimulationSessionDocument",
    "SimulationSessionDocumentPage",
    "SimulationToolCallBooleanResult",
    "SimulationToolCallNumberResult",
    "SimulationToolCallObjectResult",
    "SimulationToolCallResult",
    "SimulationToolCallStringResult",
    "async_create_state_document",
    "async_delete_state_document",
    "async_end_run",
    "async_end_session",
    "async_generate_message",
    "async_get_state_document",
    "async_list_state_documents",
    "async_patch_state_document",
    "async_put_state_document",
    "async_simulate_tool_call",
    "async_start_run",
    "async_start_session",
    "create_state_document",
    "delete_state_document",
    "end_run",
    "end_session",
    "generate_message",
    "get_state_document",
    "list_state_documents",
    "patch_state_document",
    "put_state_document",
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
# openapi.yaml: maxLength of SimulationScenarioListItem.name, SimulationRunStartRequest.agent_version and
# SimulationToolCallRequest.tool_name. The API strips scenario and tool names before it checks them.
_MAX_NAME_LENGTH = 128
# openapi.yaml: maxItems of SimulationMessageGenerateRequest.messages.
_MAX_MESSAGES = 1000
# Not in openapi.yaml: the API limits SimulationMessageGenerateRequest.messages to 4 MiB as JSON.
_MAX_MESSAGES_BYTES = 4 * 1024 * 1024
# Not in openapi.yaml: the API limits SimulationToolCallRequest.arguments to 64 KiB as compact ASCII JSON.
_MAX_TOOL_ARGUMENTS_BYTES = 64 * 1024
# openapi.yaml: pattern of the collection and key path parameters of the state routes. The API also refuses "." and
# "..", because they are dot segments in a URL path.
_COLLECTION_PATTERN = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_KEY_PATTERN = re.compile(r"[A-Za-z0-9_.:-]{1,256}")
_DOT_SEGMENTS = (".", "..")
# openapi.yaml: minimum and maximum of the limit query parameter of the state list route.
_MAX_STATE_PAGE_LIMIT = 1000
# openapi.yaml: maxProperties of SimulationSessionStartRequest.initial_state.
_MAX_INITIAL_STATE_COLLECTIONS = 10_000
# Not in openapi.yaml: the API limits the state of a session to 10,000 documents.
_MAX_STATE_SESSION_DOCUMENTS = 10_000
# Not in openapi.yaml: the API refuses a state value with an object or array nested deeper than 64 levels. The value
# itself is level 1.
_MAX_STATE_DEPTH = 64
# The state versions are Postgres bigint values that start at 1.
_MAX_STATE_VERSION = 2**63 - 1
# The SDK does not check the size limits of the state: 1 MiB for each document, and 10 MiB for each session. The API
# counts the length of a value as Postgres prints it, and the SDK cannot compute that length.

# Error codes in the "standard_error" object of an API error body.
_EXTERNAL_SERVICE_UNREACHABLE = 7003
_EXTERNAL_SERVICE_TIMED_OUT = 7004
_EXTERNAL_SERVICE_BAD_RESPONSE = 7005
_MODEL_INTEGRATION_UNAVAILABLE = 7015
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
_SESSION_ENDED = 13857
_STATE_DOCUMENT_NOT_FOUND = 13858
_STATE_DOCUMENT_EXISTS = 13859
_STATE_DOCUMENT_TOO_LARGE = 13861
_STATE_QUOTA_EXCEEDED = 13862
_STATE_TOO_LARGE_FOR_TOOL_CALL = 13863
# A session start whose initial_state is over the session's state quota. Earlier API versions answer 409 with
# _STATE_QUOTA_EXCEEDED instead.
_INITIAL_STATE_OVER_QUOTA = 13864

# Route templates. Error messages use them, so the messages hold no request data.
_LIST_PROJECTS_ROUTE = "/projects"
_QUERY_SCENARIOS_ROUTE = "/projects/{project_id}/simulation-scenarios/query"
_START_RUN_ROUTE = "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs"
_START_SESSION_ROUTE = f"{_START_RUN_ROUTE}/{{run_id}}/sessions"
_GENERATE_MESSAGE_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/messages"
_SIMULATE_TOOL_CALL_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/tool-calls"
_END_RUN_ROUTE = f"{_START_RUN_ROUTE}/{{run_id}}/end"
_END_SESSION_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/end"
_STATE_DOCUMENTS_ROUTE = f"{_START_SESSION_ROUTE}/{{session_id}}/state/collections/{{collection}}/documents"
_STATE_DOCUMENT_ROUTE = f"{_STATE_DOCUMENTS_ROUTE}/{{key}}"

_READ_PROJECTS = "read projects"
_READ_SCENARIOS = "read scenarios"
_RUN_SIMULATIONS = "create simulation runs"

_MESSAGES_ADAPTER: TypeAdapter[list[CoreMessage]] = TypeAdapter(list[CoreMessage])


# --- Response contract -------------------------------------------------------------------------------------------


class _RunStartWire(SimulationRun):
    model_config = ConfigDict(extra="ignore")

    agent_stream_id: UUID4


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


class _EndStateWire(BaseModel):
    """The fields that both end responses share."""

    model_config = ConfigDict(extra="ignore")

    id: UUID
    status: StrictStr
    ended_at: datetime


class _RunEndStateWire(_EndStateWire):
    """A run's end response. The SDK does not return ``sessions_ended``, but the contract requires it."""

    sessions_ended: Annotated[StrictInt, Field(ge=0)]


class _SimulationSessionDocumentWire(SimulationSessionDocument):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _SimulationSessionDocumentPageWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    # The contract gives both fields a default.
    documents: list[_SimulationSessionDocumentWire] = Field(default_factory=list)
    next_starting_after: StrictStr | None = None


class _ScenarioWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID
    name: StrictStr


class _ScenarioQueryWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    scenarios: list[_ScenarioWire]


class _ProjectWire(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: UUID


_PROJECTS_ADAPTER: TypeAdapter[list[_ProjectWire]] = TypeAdapter(list[_ProjectWire])


# The public tool-result models forbid extra fields. These wire variants ignore fields that a newer API adds.
class _SimulationToolCallStringResultWire(SimulationToolCallStringResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _SimulationToolCallBooleanResultWire(SimulationToolCallBooleanResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _SimulationToolCallNumberResultWire(SimulationToolCallNumberResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


class _SimulationToolCallObjectResultWire(SimulationToolCallObjectResult):
    model_config = ConfigDict(frozen=True, extra="ignore")


_TOOL_RESULT_ADAPTER: TypeAdapter[
    _SimulationToolCallStringResultWire
    | _SimulationToolCallBooleanResultWire
    | _SimulationToolCallNumberResultWire
    | _SimulationToolCallObjectResultWire
] = TypeAdapter(
    Annotated[
        _SimulationToolCallStringResultWire
        | _SimulationToolCallBooleanResultWire
        | _SimulationToolCallNumberResultWire
        | _SimulationToolCallObjectResultWire,
        Field(discriminator="return_type"),
    ]
)
_PUBLIC_TOOL_RESULTS: dict[str, type[SimulationToolCallResult]] = {
    "string": SimulationToolCallStringResult,
    "boolean": SimulationToolCallBooleanResult,
    "number": SimulationToolCallNumberResult,
    "object": SimulationToolCallObjectResult,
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


def _parse_projects(response: httpx.Response) -> list[_ProjectWire]:
    try:
        return _PROJECTS_ADAPTER.validate_json(response.content)
    except ValidationError as error:
        raise InvalidResponseError(_LIST_PROJECTS_ROUTE, response.status_code, _contract_violations(error)) from None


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
        with self._lock:
            self._entries[key] = (value, _now())
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    def discard(self, key: _CacheKey) -> None:
        with self._lock:
            self._entries.pop(key, None)


def _new_cache() -> _TTLCache:
    return _TTLCache(_NAME_CACHE_MAX_ENTRIES)


@dataclass(frozen=True)
class _NameCaches:
    """The name caches of one API client."""

    projects: _TTLCache = field(default_factory=_new_cache)
    scenarios: _TTLCache = field(default_factory=_new_cache)


_NAME_CACHES_KEY = "simulations.name_caches"
_name_caches_lock = threading.Lock()


def _name_caches(client: ApiClient) -> _NameCaches:
    """Return the name caches of ``client``.

    The caches live on the client, so a new configuration, for example after a credential change, starts with empty
    caches. A client type that holds no SDK state gets new, empty caches at each call.
    """
    if not isinstance(client, _ControlPlaneApiClient):
        return _NameCaches()
    with _name_caches_lock:
        caches = client._sdk_state.get(_NAME_CACHES_KEY)
        if not isinstance(caches, _NameCaches):
            caches = _NameCaches()
            client._sdk_state[_NAME_CACHES_KEY] = caches
    return caches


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


# --- Input validation --------------------------------------------------------------------------------------------


def _parse_uuid(value: object, name: str, *, require_version4: bool = False) -> UUID:
    if isinstance(value, UUID):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = UUID(value.strip())
        except ValueError:
            raise ValueError(f"{name} must be a UUID; got {value!r}.") from None
    else:
        raise ValueError(f"{name} must be a UUID or a str; got {type(value).__name__}.")
    if require_version4:
        _require_version4(parsed, name)
    return parsed


def _require_version4(value: UUID, name: str) -> None:
    # The API paths take version 4 project and scenario IDs (openapi.yaml: format uuid4). Run and session IDs can have
    # any version.
    if value.version != 4:
        raise ValueError(f"{name} must be a version 4 UUID; got {value}.")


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
    body: SimulationRunStartRequest


def _run_target(
    *,
    scenario_name: str | None,
    scenario_id: UUID | str | None,
    project_name: str | None,
    project_id: UUID | str | None,
    agent_version: str | None,
    started_via: SimulationRunStartedVia | str,
) -> _RunTarget:
    if project_id is not None and project_name is not None:
        raise ValueError("Pass project_id or project_name, not both.")
    if (scenario_id is None) == (scenario_name is None):
        raise ValueError("Pass exactly one of scenario_id or scenario_name.")

    if project_id is not None:
        resolved_project_id: UUID | None = _parse_uuid(project_id, "project_id", require_version4=True)
        resolved_project_name = None
    else:
        if project_name is not None:
            _require_instance(project_name, str, "project_name")
            # The project resolver treats a blank name as missing and falls back to the environment. Reject it, so
            # that an explicit blank name never selects another project.
            if not project_name.strip():
                raise ValueError("project_name must not be blank.")
        env_id, resolved_project_name = _resolve_project_identifiers(None, project_name)
        resolved_project_id = (
            None if env_id is None else _parse_uuid(env_id, "SPLUNK_AO_PROJECT_ID", require_version4=True)
        )
        if resolved_project_id is None and resolved_project_name is None:
            raise ValueError(
                "No project specified. Pass project_name or project_id, or set SPLUNK_AO_PROJECT or "
                "SPLUNK_AO_PROJECT_ID."
            )

    if scenario_id is not None:
        resolved_scenario_id: UUID | None = _parse_uuid(scenario_id, "scenario_id", require_version4=True)
        resolved_scenario_name = None
    else:
        resolved_scenario_id = None
        resolved_scenario_name = _check_name(scenario_name, "scenario_name")

    if agent_version is not None:
        _require_instance(agent_version, str, "agent_version")
        if not 1 <= len(agent_version) <= _MAX_NAME_LENGTH or not agent_version.strip():
            raise ValueError(f"agent_version must have 1 to {_MAX_NAME_LENGTH} characters and must not be blank.")

    body = SimulationRunStartRequest(
        agent_version=UNSET if agent_version is None else agent_version,
        started_via=_ApiSimulationRunStartedVia(SimulationRunStartedVia(started_via).value),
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


def _tool_call_body(tool_name: str, arguments: Mapping[str, Any] | None) -> SimulationToolCallRequest:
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
    return SimulationToolCallRequest(
        tool_name=name, arguments=SimulationToolCallRequestArguments.from_dict(json.loads(encoded))
    )


def _check_state_name(value: object, name: str, pattern: re.Pattern[str], characters: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a str; got {type(value).__name__}.")
    # The generated client formats the name into the URL path. A str subclass, such as a member of a plain
    # (str, Enum), formats as its own name, so use the str value.
    text = str.__str__(value)
    if text in _DOT_SEGMENTS or pattern.fullmatch(text) is None:
        raise ValueError(f'{name} must have {characters}, and must not be "." or "..".')
    return text


def _check_collection(value: object, name: str = "collection") -> str:
    characters = "1 to 128 characters from A-Z, a-z, 0-9, '_', '.' and '-'"
    return _check_state_name(value, name, _COLLECTION_PATTERN, characters)


def _check_key(value: object, name: str = "key") -> str:
    characters = "1 to 256 characters from A-Z, a-z, 0-9, '_', '.', ':' and '-'"
    return _check_state_name(value, name, _KEY_PATTERN, characters)


def _check_int(value: object, name: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an int; got {type(value).__name__}.")
    # An int subclass, such as a member of a plain (int, Enum), formats as its own name, so use the int value.
    number = int.__int__(value)
    if not minimum <= number <= maximum:
        raise ValueError(f"{name} must be from {minimum} to {maximum}; got {number}.")
    return number


def _check_state_structure(value: Mapping[Any, Any], name: str) -> None:
    """Check what ``json.dumps`` does not: ``str`` keys at every level, and the depth limit of the API.

    ``json.dumps`` turns a nested ``int`` key into a ``str`` key, so two keys can collide and one member is lost. The
    walk uses a stack and stops at the depth limit, so a deep or circular value cannot exhaust the Python stack.
    """
    pending: list[tuple[object, int]] = [(value, 1)]
    while pending:
        item, depth = pending.pop()
        if not isinstance(item, (Mapping, list, tuple)):
            continue
        if depth > _MAX_STATE_DEPTH:
            raise ValueError(f"{name} must not have objects or arrays nested deeper than {_MAX_STATE_DEPTH} levels.")
        if isinstance(item, Mapping):
            if not all(isinstance(member, str) for member in item):
                raise ValueError(f"{name} must have str keys only, at every level.")
            pending.extend((member, depth + 1) for member in item.values())
        else:
            pending.extend((member, depth + 1) for member in item)


def _mapping_as_object(value: object) -> dict[Any, Any]:
    """Encode a nested mapping that is not a ``dict`` as a JSON object. ``json.dumps`` calls this for other types."""
    if isinstance(value, Mapping):
        return dict(value)
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _state_value(value: object, name: str) -> dict[str, Any]:
    """Return ``value`` as the JSON object that the API receives."""
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping (a JSON object); got {type(value).__name__}.")
    _check_state_structure(value, name)
    try:
        # The request body is UTF-8, so a lone surrogate cannot be sent. The structure check accepts any mapping at
        # every level, so encode each nested mapping as a JSON object too.
        encoded = json.dumps(dict(value), ensure_ascii=False, allow_nan=False, default=_mapping_as_object)
        encoded.encode()
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be JSON-serializable: {error}") from None
    decoded: dict[str, Any] = json.loads(encoded)
    return decoded


def _if_match(if_version: int | None) -> str | Unset:
    if if_version is None:
        return UNSET
    # The version as its ETag value. The API also takes a bare number.
    return f'"{_check_int(if_version, "if_version", 1, _MAX_STATE_VERSION)}"'


def _initial_state_body(
    initial_state: Mapping[str, Mapping[str, Mapping[str, Any]]] | None,
) -> SimulationSessionStartRequest | None:
    if initial_state is None:
        return None
    _require_instance(initial_state, Mapping, "initial_state", "a mapping of collection names to documents")
    if len(initial_state) > _MAX_INITIAL_STATE_COLLECTIONS:
        raise ValueError(f"initial_state must have at most {_MAX_INITIAL_STATE_COLLECTIONS} collections.")
    payload: dict[str, dict[str, dict[str, Any]]] = {}
    document_count = 0
    for collection, documents in initial_state.items():
        name = _check_collection(collection, "each collection name of initial_state")
        _require_instance(documents, Mapping, f"initial_state[{name!r}]", "a mapping of keys to documents")
        document_count += len(documents)
        if document_count > _MAX_STATE_SESSION_DOCUMENTS:
            raise ValueError(
                f"initial_state must have at most {_MAX_STATE_SESSION_DOCUMENTS} documents in all collections."
            )
        checked: dict[str, dict[str, Any]] = {}
        for key, value in documents.items():
            checked_key = _check_key(key, f"each key of initial_state[{name!r}]")
            checked[checked_key] = _state_value(value, f"initial_state[{name!r}][{checked_key!r}]")
        payload[name] = checked
    return SimulationSessionStartRequest.from_dict({"initial_state": payload})


# --- Error mapping -----------------------------------------------------------------------------------------------

_APIError = TypeVar("_APIError", bound=SplunkAOAPIError)


def _error_code(response: httpx.Response) -> int | None:
    """Return the error code of an API error body. Read nothing else: the other fields can echo request content."""
    try:
        body = response.json()
    except ValueError:
        return None
    if not isinstance(body, dict):
        return None
    standard_error = body.get("standard_error")
    if not isinstance(standard_error, dict):
        return None
    code = standard_error.get("error_code")
    if isinstance(code, int) and not isinstance(code, bool):
        return code
    return None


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
    collection: str | None = None
    key: str | None = None
    # True when the request writes a state value, so that a 422 can name the values that the API cannot store.
    writes_state: bool = False


def _state_document_name(context: _ErrorContext) -> str:
    if context.key is None:
        return f'The new state document in collection "{context.collection}"'
    return f'State document "{context.key}" in collection "{context.collection}"'


def _raise_api_error(response: httpx.Response, context: _ErrorContext) -> NoReturn:
    # Each message is SDK text, chosen by the status and the error code. The "detail" and the validation errors of an
    # API error can echo prompts or tool arguments, so no message copies them. The error's content keeps the raw body.
    status = response.status_code
    content = response.content
    code = _error_code(response)

    if status == 400:
        raise _api_error(BadRequestError, status, content, f"The API rejected the request to {context.route}.")
    if status == 401:
        raise _api_error(
            AuthenticationError,
            status,
            content,
            "Authentication failed. Check SPLUNK_AO_API_KEY (standalone) or SPLUNK_AO_O11Y_TOKEN and "
            "SPLUNK_AO_O11Y_API_TOKEN (O11y Cloud).",
        )
    if status == 403:
        scope = "" if context.project_id is None else f" in project {context.project_id}"
        raise _api_error(
            ForbiddenError,
            status,
            content,
            f"Permission denied. Your credentials need permission to {context.permission}{scope}.",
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
        elif code == _STATE_DOCUMENT_NOT_FOUND:
            message = (
                f'State document "{context.key}" was not found in collection "{context.collection}" of simulation '
                f"session {context.session_id}."
            )
        elif code == _BRIEF_NOT_FOUND and context.session_id is not None:
            message = (
                f"The actor brief of simulation session {context.session_id} is no longer in scenario "
                f"{context.scenario_id}. Start a new run."
            )
        else:
            message = f"The API did not find a resource for {context.route}."
        raise _api_error(NotFoundError, status, content, message)
    if status == 409:
        if code in (_RUN_ENDED, _RUN_ENDED_FOR_MESSAGES):
            message = f"Simulation run {context.run_id} has ended. Start a new run."
        elif code == _SESSION_ENDED:
            message = f"Simulation session {context.session_id} has ended. Start a new session."
        elif code == _STATE_DOCUMENT_EXISTS:
            message = (
                f'Collection "{context.collection}" of simulation session {context.session_id} already has a state '
                f'document with key "{context.key}".'
            )
        elif code == _STATE_QUOTA_EXCEEDED and context.session_id is None:
            message = "initial_state is larger than the state quota of a session allows."
        elif code == _STATE_QUOTA_EXCEEDED:
            message = (
                f"The write would put the state of simulation session {context.session_id} over its quota. Delete "
                "state documents, then retry."
            )
        else:
            message = f"The request to {context.route} conflicts with the current state."
        raise _api_error(ConflictError, status, content, message)
    if status == 412:
        if context.collection is not None and context.key is not None:
            # A put also gets 412 when if_version names a document that does not exist.
            message = (
                f"{_state_document_name(context)} does not have the version that if_version names, or it does not "
                "exist. Read it again, then retry."
            )
        else:
            message = f"A precondition of the request to {context.route} does not hold."
        raise _api_error(PreconditionFailedError, status, content, message)
    if status == 413:
        message = f"The request body to {context.route} is larger than the API accepts."
        if context.writes_state and context.session_id is None:
            # Only a session start with initial_state writes state without a session ID.
            message += (
                " Start the session with less initial_state, then write the other documents with "
                "create_state_document() or put_state_document()."
            )
        raise _api_error(BadRequestError, status, content, message)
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
        elif code == _MODEL_INTEGRATION_UNAVAILABLE:
            message = (
                f"The model integration that scenario {context.scenario_id} selects is not available to you. Select "
                "an integration and a model that you can use."
            )
        elif code == _STATE_DOCUMENT_TOO_LARGE and context.collection is None:
            message = "A document of initial_state is larger than the size limit of a state document."
        elif code == _STATE_DOCUMENT_TOO_LARGE:
            message = f"{_state_document_name(context)} would be larger than the size limit of a state document."
        elif code == _INITIAL_STATE_OVER_QUOTA:
            message = "initial_state is larger than the state quota of a session allows."
        elif code == _STATE_TOO_LARGE_FOR_TOOL_CALL:
            message = (
                f"The state of simulation session {context.session_id} is too large for a simulated tool call. Delete "
                "state documents, then retry."
            )
        elif context.writes_state:
            message = (
                f"The API rejected the request to {context.route}. A state value must not hold a number outside the "
                "64-bit integer range, a non-zero number closer to zero than 1e-15, the character U+0000, or objects "
                "or arrays nested deeper than 64 levels."
            )
        else:
            message = f"The API rejected the request to {context.route}."
        raise _api_error(BadRequestError, status, content, message)
    if status == 429:
        raise _api_error(RateLimitError, status, content, "Rate limit exceeded. Wait before you retry.")
    if status >= 500:
        if code == _EXTERNAL_SERVICE_UNREACHABLE:
            message = f"The API could not connect to the simulation service for {context.route}. Retry later."
        elif code == _EXTERNAL_SERVICE_TIMED_OUT:
            message = f"The simulation service timed out for {context.route}. Retry the request."
        elif code == _EXTERNAL_SERVICE_BAD_RESPONSE:
            message = f"The simulation service returned an unexpected response for {context.route}."
        else:
            message = f"The API failed to process the request to {context.route}."
        raise _api_error(ServerError, status, content, message)
    raise _api_error(SplunkAOAPIError, status, content, f"The API returned an unexpected status for {context.route}.")


def _check_ok(response: httpx.Response, context: _ErrorContext, expected: tuple[int, ...] = (200,)) -> None:
    """Raise unless the status is one of the ``expected`` success statuses that the API documents for the route."""
    if response.status_code in expected:
        return
    if 200 <= response.status_code < 300:
        documented = " or ".join(str(status) for status in expected)
        reason = f"the API documents HTTP {documented} only"
        raise InvalidResponseError(context.route, response.status_code, reason=reason)
    _raise_api_error(response, context)


def _is_session_not_found(response: httpx.Response) -> bool:
    return response.status_code == 404 and _error_code(response) == _SESSION_NOT_FOUND


def _raise_if_stale(response: httpx.Response, *ids: _ResolvedId) -> None:
    if response.status_code != 404:
        return
    code = _error_code(response)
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


def _cached_project(
    caches: _NameCaches, target: _RunTarget, *, use_cache: bool
) -> tuple[_ResolvedId | None, _CacheKey]:
    if target.project_id is not None:
        return _ResolvedId(target.project_id, _PROJECT_NOT_FOUND), ()
    assert target.project_name is not None
    key = (target.project_name,)
    cached = caches.projects.get(key) if use_cache else None
    if use_cache:
        _log_cache_lookup("project", cached, {"project_name": target.project_name})
    if cached is None:
        return None, key
    return _ResolvedId(cached, _PROJECT_NOT_FOUND, caches.projects, key), key


def _projects_kwargs(name: str) -> dict[str, Any]:
    return _list_projects_api._get_kwargs(project_name=name, type_=ProjectType.GEN_AI)


def _project_from_response(response: httpx.Response, name: str, key: _CacheKey, caches: _NameCaches) -> _ResolvedId:
    _check_ok(response, _ErrorContext(_LIST_PROJECTS_ROUTE, _READ_PROJECTS))
    projects = _parse_projects(response)
    if not projects:
        raise _project_not_found_error(None, name)
    # The API filters by exact name. Like Projects.get, take the first match.
    value = projects[0].id
    caches.projects.put(key, value)
    return _ResolvedId(value, _PROJECT_NOT_FOUND)


def _cached_scenario(
    caches: _NameCaches, target: _RunTarget, project: _ResolvedId, *, use_cache: bool
) -> tuple[_ResolvedId | None, _CacheKey]:
    if target.scenario_id is not None:
        return _ResolvedId(target.scenario_id, _SCENARIO_NOT_FOUND), ()
    assert target.scenario_name is not None
    key = (str(project.value), _name_key(target.scenario_name))
    cached = caches.scenarios.get(key) if use_cache else None
    if use_cache:
        _log_cache_lookup("scenario", cached, {"project_id": str(project.value), "scenario_name": target.scenario_name})
    if cached is None:
        return None, key
    return _ResolvedId(cached, _SCENARIO_NOT_FOUND, caches.scenarios, key), key


def _query_kwargs(project_id: UUID, name: str) -> dict[str, Any]:
    name_filter = SimulationScenarioNameFilter(
        operator=SimulationScenarioNameFilterOperator.EQ, value=name, case_sensitive=False
    )
    # limit=2 is enough to detect a duplicate name.
    return _query_api._get_kwargs(
        str(project_id), body=ListSimulationScenarioParams(filters=[name_filter]), starting_token=0, limit=2
    )


def _scenario_from_query(
    response: httpx.Response, project_id: UUID, name: str, key: _CacheKey, caches: _NameCaches
) -> _ResolvedId:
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
    caches.scenarios.put(key, value)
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


def _start_session_kwargs(
    run: SimulationRun, initial_state: Mapping[str, Mapping[str, Mapping[str, Any]]] | None
) -> dict[str, Any]:
    _require_instance(run, SimulationRun, "run")
    _require_version4(run.project_id, "run.project_id")
    _require_version4(run.scenario_id, "run.scenario_id")
    # Without an initial state, the body is None, so the request has no body.
    kwargs = _start_session_api._get_kwargs(
        str(run.project_id), str(run.scenario_id), run.simulation_run_id, body=_initial_state_body(initial_state)
    )
    if initial_state is None:
        # A request without a body has no Content-Type header, as before the API took a body.
        kwargs["content_headers"].pop("Content-Type", None)
    return kwargs


def _session_from_response(response: httpx.Response, run: SimulationRun, *, writes_state: bool) -> SimulationSession:
    _check_ok(
        response,
        _ErrorContext(
            _START_SESSION_ROUTE,
            _RUN_SIMULATIONS,
            project_id=run.project_id,
            scenario_id=run.scenario_id,
            run_id=run.simulation_run_id,
            writes_state=writes_state,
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


def _run_context(route: str, run: SimulationRun) -> _ErrorContext:
    return _ErrorContext(
        route, _RUN_SIMULATIONS, project_id=run.project_id, scenario_id=run.scenario_id, run_id=run.simulation_run_id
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
    _require_version4(session.project_id, "session.project_id")
    _require_version4(session.scenario_id, "session.scenario_id")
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
    _require_version4(session.project_id, "session.project_id")
    _require_version4(session.scenario_id, "session.scenario_id")
    return _simulate_tool_call_api._get_kwargs(
        str(session.project_id),
        str(session.scenario_id),
        session.simulation_run_id,
        session.simulation_session_id,
        body=_tool_call_body(tool_name, arguments),
    )


def _tool_result_from_response(response: httpx.Response, session: SimulationSession) -> SimulationToolCallResult:
    _check_ok(response, _session_context(_SIMULATE_TOOL_CALL_ROUTE, session))
    try:
        wire = _TOOL_RESULT_ADAPTER.validate_json(response.content)
    except ValidationError as error:
        raise InvalidResponseError(
            _SIMULATE_TOOL_CALL_ROUTE, response.status_code, _contract_violations(error)
        ) from None
    # Return the public model, which forbids extra fields, not the wire variant.
    return _PUBLIC_TOOL_RESULTS[wire.return_type].model_validate(wire.model_dump())


def _end_run_kwargs(run: SimulationRun) -> dict[str, Any]:
    _require_instance(run, SimulationRun, "run")
    _require_version4(run.project_id, "run.project_id")
    _require_version4(run.scenario_id, "run.scenario_id")
    return _end_run_api._get_kwargs(str(run.project_id), str(run.scenario_id), run.simulation_run_id)


def _end_session_kwargs(session: SimulationSession) -> dict[str, Any]:
    _require_instance(session, SimulationSession, "session")
    _require_version4(session.project_id, "session.project_id")
    _require_version4(session.scenario_id, "session.scenario_id")
    return _end_session_api._get_kwargs(
        str(session.project_id), str(session.scenario_id), session.simulation_run_id, session.simulation_session_id
    )


def _check_ended(
    response: httpx.Response, context: _ErrorContext, ended_id: UUID, wire_model: type[_EndStateWire]
) -> None:
    """Check that the response is the end state of ``ended_id``."""
    _check_ok(response, context)
    wire = _parse(wire_model, response, context.route)
    if wire.id != ended_id:
        raise InvalidResponseError(context.route, response.status_code, reason="the end state is for another ID")
    if wire.status != "ended":
        raise InvalidResponseError(context.route, response.status_code, reason='the status is not "ended"')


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
    # One client sends every request, so the name lookups and the run start use the same credentials.
    caches = _name_caches(client)
    project, project_key = _cached_project(caches, target, use_cache=use_cache)
    if project is None:
        assert target.project_name is not None
        response = _send(client, _projects_kwargs(target.project_name), _LIST_PROJECTS_ROUTE)
        project = _project_from_response(response, target.project_name, project_key, caches)

    scenario, scenario_key = _cached_scenario(caches, target, project, use_cache=use_cache)
    if scenario is None:
        assert target.scenario_name is not None
        response = _send(client, _query_kwargs(project.value, target.scenario_name), _QUERY_SCENARIOS_ROUTE)
        _raise_if_stale(response, project)
        scenario = _scenario_from_query(response, project.value, target.scenario_name, scenario_key, caches)

    response = _send(client, _start_run_kwargs(project, scenario, target), _START_RUN_ROUTE)
    _raise_if_stale(response, project, scenario)
    return _run_from_response(response, project, scenario)


async def _async_start_run_once(client: ApiClient, target: _RunTarget, *, use_cache: bool) -> SimulationRun:
    caches = _name_caches(client)
    project, project_key = _cached_project(caches, target, use_cache=use_cache)
    if project is None:
        assert target.project_name is not None
        response = await _async_send(client, _projects_kwargs(target.project_name), _LIST_PROJECTS_ROUTE)
        project = _project_from_response(response, target.project_name, project_key, caches)

    scenario, scenario_key = _cached_scenario(caches, target, project, use_cache=use_cache)
    if scenario is None:
        assert target.scenario_name is not None
        response = await _async_send(client, _query_kwargs(project.value, target.scenario_name), _QUERY_SCENARIOS_ROUTE)
        _raise_if_stale(response, project)
        scenario = _scenario_from_query(response, project.value, target.scenario_name, scenario_key, caches)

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
    started_via: SimulationRunStartedVia | str = SimulationRunStartedVia.LOCAL,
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
        The scenario ID, a version 4 UUID. Pass this or ``scenario_name``.
    project_name : str, optional
        The project name. Do not pass it with ``project_id``.
    project_id : UUID or str, optional
        The project ID, a version 4 UUID. When you pass neither project argument, the SDK uses ``SPLUNK_AO_PROJECT_ID`` or
        ``SPLUNK_AO_PROJECT``. Like the other resource APIs, it does not read the project of an active
        ``splunk_ao_context``.
    agent_version : str, optional
        The version of the agent under test, 1 to 128 characters.
    started_via : SimulationRunStartedVia or str, optional
        Where the run was started from. The default is ``SimulationRunStartedVia.LOCAL``.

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
    started_via: SimulationRunStartedVia | str = SimulationRunStartedVia.LOCAL,
) -> SimulationRun:
    """Start a simulation run of a scenario. The async variant of :func:`start_run`.

    Parameters
    ----------
    scenario_name : str, optional
        The scenario name. The match ignores case and surrounding whitespace. Pass this or ``scenario_id``.
    scenario_id : UUID or str, optional
        The scenario ID, a version 4 UUID. Pass this or ``scenario_name``.
    project_name : str, optional
        The project name. Do not pass it with ``project_id``.
    project_id : UUID or str, optional
        The project ID, a version 4 UUID. When you pass neither project argument, the SDK uses ``SPLUNK_AO_PROJECT_ID`` or
        ``SPLUNK_AO_PROJECT``.
    agent_version : str, optional
        The version of the agent under test, 1 to 128 characters.
    started_via : SimulationRunStartedVia or str, optional
        Where the run was started from. The default is ``SimulationRunStartedVia.LOCAL``.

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
    """Route SDK logger spans using the session's project and agent stream IDs.

    The SDK logger and Splunk AO span processor add the session, simulation run, and scenario IDs to spans
    started in the block. The span processor uses its configured export destination. A nested logging scope
    that changes the destination inherits the conversation ID unless it supplies a session ID. A simulation
    uses a separate trace context inside a logged SDK call or a manual trace on the scenario logger. The
    caller's logging context is restored on exit.

    Parameters
    ----------
    session : SimulationSession
        The session returned by :func:`start_session` or :func:`async_start_session`.
    """
    _require_instance(session, SimulationSession, "session")
    with _simulation_logging_context(session), simulation_span_context(session.simulation_run_id, session.scenario_id):
        yield


def start_session(
    run: SimulationRun, /, *, initial_state: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None
) -> SimulationSession:
    """Start the next session of a simulation run. Each session plays one actor brief of the run.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`start_run` returned.
    initial_state : Mapping[str, Mapping[str, Mapping[str, Any]]], optional
        The session's first state: each collection name maps to its documents by key, and each document is a JSON
        object. The names, keys and values follow the rules of :func:`create_state_document`. At most 10,000
        documents in all collections. The documents count toward the session's state quota. The default is an empty
        state.

    Returns
    -------
    SimulationSession
        The started session. Pass it to :func:`generate_message`, :func:`simulate_tool_call` and the state functions.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``, its project or scenario ID is not a version 4 UUID, or ``initial_state``
        has the wrong type, an invalid name, key or value, or more than 10,000 documents. The SDK sends no request.
    NotFoundError
        If the run does not exist.
    ConflictError
        If the run has ended. An API version before error 13864 also raises it when ``initial_state`` is larger than
        the 10 MiB state quota of a session.
    BadRequestError
        If the run has no actor briefs, ``initial_state`` is larger than the 10 MiB state quota of a session, a
        document of ``initial_state`` is larger than 1 MiB, the request body is larger than the API accepts, or the
        API rejects the request.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _start_session_kwargs(run, initial_state)
    response = _send(_api_client(), kwargs, _START_SESSION_ROUTE)
    return _session_from_response(response, run, writes_state=initial_state is not None)


async def async_start_session(
    run: SimulationRun, /, *, initial_state: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None
) -> SimulationSession:
    """Start the next session of a simulation run. The async variant of :func:`start_session`.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`async_start_run` returned.
    initial_state : Mapping[str, Mapping[str, Mapping[str, Any]]], optional
        The session's first state: each collection name maps to its documents by key, and each document is a JSON
        object. The names, keys and values follow the rules of :func:`create_state_document`. At most 10,000
        documents in all collections. The documents count toward the session's state quota. The default is an empty
        state.

    Returns
    -------
    SimulationSession
        The started session. Pass it to :func:`async_generate_message`, :func:`async_simulate_tool_call` and the
        async state functions.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``, its project or scenario ID is not a version 4 UUID, or ``initial_state``
        has the wrong type, an invalid name, key or value, or more than 10,000 documents. The SDK sends no request.
    NotFoundError
        If the run does not exist.
    ConflictError
        If the run has ended. An API version before error 13864 also raises it when ``initial_state`` is larger than
        the 10 MiB state quota of a session.
    BadRequestError
        If the run has no actor briefs, ``initial_state`` is larger than the 10 MiB state quota of a session, a
        document of ``initial_state`` is larger than 1 MiB, the request body is larger than the API accepts, or the
        API rejects the request.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _start_session_kwargs(run, initial_state)
    response = await _async_send(_api_client(), kwargs, _START_SESSION_ROUTE)
    return _session_from_response(response, run, writes_state=initial_state is not None)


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
        If ``session`` or an item of ``messages`` has the wrong type, ``messages`` is too large, a message has
        content that the API does not accept, or the project or scenario ID of ``session`` is not a version 4 UUID.
        The SDK sends no request.
    NotFoundError
        If the session, the run or the actor brief of the session does not exist.
    ConflictError
        If the run or the session has ended.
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
        If ``session`` or an item of ``messages`` has the wrong type, ``messages`` is too large, a message has
        content that the API does not accept, or the project or scenario ID of ``session`` is not a version 4 UUID.
        The SDK sends no request.
    NotFoundError
        If the session, the run or the actor brief of the session does not exist.
    ConflictError
        If the run or the session has ended.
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
) -> SimulationToolCallResult:
    """Simulate the output of a tool call that the agent makes in a session.

    The simulated tool reads the session's state, so its output can depend on the state documents. The SDK retries
    when the API does not find the session, as :func:`generate_message` does.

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
    SimulationToolCallResult
        A ``SimulationToolCallStringResult``, ``SimulationToolCallBooleanResult``, ``SimulationToolCallNumberResult`` or ``SimulationToolCallObjectResult``.

    Raises
    ------
    ValueError
        If ``session``, ``tool_name`` or ``arguments`` has the wrong type or an invalid value, or the project or
        scenario ID of ``session`` is not a version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the run or the session has ended.
    BadRequestError
        If the session's state is too large for a simulated tool call, or the API rejects the request.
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
) -> SimulationToolCallResult:
    """Simulate the output of a tool call. The async variant of :func:`simulate_tool_call`.

    The simulated tool reads the session's state. The SDK retries when the API does not find the session, as
    :func:`async_generate_message` does.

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
    SimulationToolCallResult
        A ``SimulationToolCallStringResult``, ``SimulationToolCallBooleanResult``, ``SimulationToolCallNumberResult`` or ``SimulationToolCallObjectResult``.

    Raises
    ------
    ValueError
        If ``session``, ``tool_name`` or ``arguments`` has the wrong type or an invalid value, or the project or
        scenario ID of ``session`` is not a version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the run or the session has ended.
    BadRequestError
        If the session's state is too large for a simulated tool call, or the API rejects the request.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _simulate_tool_call_kwargs(session, tool_name, arguments)
    response = await _async_send_with_session_retry(_api_client(), kwargs, _SIMULATE_TOOL_CALL_ROUTE)
    return _tool_result_from_response(response, session)


def end_session(session: SimulationSession, /) -> None:
    """End a simulation session. An ended session takes no new messages or tool calls.

    Ending a session that has ended succeeds and changes nothing, so a retried call does not fail. The end of a
    conversation (``GeneratedMessage.conversation_ended``) does not end the session. When the API does not find the
    session, the SDK retries after each delay in ``SESSION_LOOKUP_RETRY_DELAYS_SECONDS``.

    For a short time after the end, a message or tool call in the session can still succeed.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.

    Raises
    ------
    ValueError
        If ``session`` is not a ``SimulationSession``, or its project or scenario ID is not a version 4 UUID. The SDK
        sends no request.
    NotFoundError
        If the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract, or it does not show this session as ended.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _end_session_kwargs(session)
    response = _send_with_session_retry(_api_client(), kwargs, _END_SESSION_ROUTE)
    _check_ended(response, _session_context(_END_SESSION_ROUTE, session), session.simulation_session_id, _EndStateWire)


async def async_end_session(session: SimulationSession, /) -> None:
    """End a simulation session. The async variant of :func:`end_session`.

    Ending a session that has ended succeeds and changes nothing. When the API does not find the session, the SDK
    retries after each delay in ``SESSION_LOOKUP_RETRY_DELAYS_SECONDS``.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.

    Raises
    ------
    ValueError
        If ``session`` is not a ``SimulationSession``, or its project or scenario ID is not a version 4 UUID. The SDK
        sends no request.
    NotFoundError
        If the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract, or it does not show this session as ended.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _end_session_kwargs(session)
    response = await _async_send_with_session_retry(_api_client(), kwargs, _END_SESSION_ROUTE)
    _check_ended(response, _session_context(_END_SESSION_ROUTE, session), session.simulation_session_id, _EndStateWire)


def end_run(run: SimulationRun, /) -> None:
    """End a simulation run and each active session of the run.

    An ended run takes no new sessions, and its sessions take no new messages or tool calls. Ending a run that has
    ended succeeds and changes nothing, so a retried call does not fail.

    For a short time after the end, a message or tool call in a session of the run can still succeed.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`start_run` returned.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``, or its project or scenario ID is not a version 4 UUID. The SDK sends
        no request.
    NotFoundError
        If the run does not exist.
    InvalidResponseError
        If the response does not match the API contract, or it does not show this run as ended.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _end_run_kwargs(run)
    response = _send(_api_client(), kwargs, _END_RUN_ROUTE)
    _check_ended(response, _run_context(_END_RUN_ROUTE, run), run.simulation_run_id, _RunEndStateWire)


async def async_end_run(run: SimulationRun, /) -> None:
    """End a simulation run and each active session of the run. The async variant of :func:`end_run`.

    Ending a run that has ended succeeds and changes nothing.

    Parameters
    ----------
    run : SimulationRun
        The run that :func:`async_start_run` returned.

    Raises
    ------
    ValueError
        If ``run`` is not a ``SimulationRun``, or its project or scenario ID is not a version 4 UUID. The SDK sends
        no request.
    NotFoundError
        If the run does not exist.
    InvalidResponseError
        If the response does not match the API contract, or it does not show this run as ended.
    SplunkAOAPIError
        For other API failures.
    """
    kwargs = _end_run_kwargs(run)
    response = await _async_send(_api_client(), kwargs, _END_RUN_ROUTE)
    _check_ended(response, _run_context(_END_RUN_ROUTE, run), run.simulation_run_id, _RunEndStateWire)


# --- Session state -------------------------------------------------------------------------------------------------
#
# Every state call reads the API's primary database, so a new session is visible at once. The state calls do not
# retry when the API does not find the session.


@dataclass(frozen=True)
class _StateRequest:
    """The request arguments of a state call, and the error context of its response."""

    kwargs: dict[str, Any]
    context: _ErrorContext


def _state_path(session: SimulationSession) -> tuple[str, str, UUID, UUID]:
    _require_instance(session, SimulationSession, "session")
    _require_version4(session.project_id, "session.project_id")
    _require_version4(session.scenario_id, "session.scenario_id")
    return str(session.project_id), str(session.scenario_id), session.simulation_run_id, session.simulation_session_id


def _state_context(
    route: str, session: SimulationSession, collection: str, key: str | None = None, *, writes_state: bool = False
) -> _ErrorContext:
    return replace(_session_context(route, session), collection=collection, key=key, writes_state=writes_state)


def _list_state_request(
    session: SimulationSession, collection: str, limit: int | None, starting_after: str | None
) -> _StateRequest:
    path = _state_path(session)
    name = _check_collection(collection)
    page_limit: int | Unset = UNSET if limit is None else _check_int(limit, "limit", 1, _MAX_STATE_PAGE_LIMIT)
    after: str | Unset = UNSET if starting_after is None else _check_key(starting_after, "starting_after")
    kwargs = _list_state_documents_api._get_kwargs(*path, name, limit=page_limit, starting_after=after)
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENTS_ROUTE, session, name))


def _create_state_request(
    session: SimulationSession, collection: str, value: Mapping[str, Any], key: str | None
) -> _StateRequest:
    path = _state_path(session)
    name = _check_collection(collection)
    checked_key = None if key is None else _check_key(key)
    body = SimulationSessionDocumentCreateRequest(
        value=SimulationSessionDocumentCreateRequestValue.from_dict(_state_value(value, "value")),
        key=UNSET if checked_key is None else checked_key,
    )
    kwargs = _create_state_document_api._get_kwargs(*path, name, body=body)
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENTS_ROUTE, session, name, checked_key, writes_state=True))


def _document_target(
    session: SimulationSession, collection: str, key: str
) -> tuple[tuple[str, str, UUID, UUID], str, str]:
    return _state_path(session), _check_collection(collection), _check_key(key)


def _get_state_request(session: SimulationSession, collection: str, key: str) -> _StateRequest:
    path, name, checked_key = _document_target(session, collection, key)
    kwargs = _get_state_document_api._get_kwargs(*path, name, checked_key)
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENT_ROUTE, session, name, checked_key))


def _put_state_request(
    session: SimulationSession, collection: str, key: str, value: Mapping[str, Any], if_version: int | None
) -> _StateRequest:
    path, name, checked_key = _document_target(session, collection, key)
    body = PutSimulationSessionDocumentValue.from_dict(_state_value(value, "value"))
    kwargs = _put_state_document_api._get_kwargs(*path, name, checked_key, body=body, if_match=_if_match(if_version))
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENT_ROUTE, session, name, checked_key, writes_state=True))


def _patch_state_request(
    session: SimulationSession, collection: str, key: str, patch: Mapping[str, Any], if_version: int | None
) -> _StateRequest:
    path, name, checked_key = _document_target(session, collection, key)
    body = PatchSimulationSessionDocumentPatch.from_dict(_state_value(patch, "patch"))
    kwargs = _patch_state_document_api._get_kwargs(*path, name, checked_key, body=body, if_match=_if_match(if_version))
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENT_ROUTE, session, name, checked_key, writes_state=True))


def _delete_state_request(
    session: SimulationSession, collection: str, key: str, if_version: int | None
) -> _StateRequest:
    path, name, checked_key = _document_target(session, collection, key)
    kwargs = _delete_state_document_api._get_kwargs(*path, name, checked_key, if_match=_if_match(if_version))
    return _StateRequest(kwargs, _state_context(_STATE_DOCUMENT_ROUTE, session, name, checked_key))


def _is_valid_key(key: str) -> bool:
    return key not in _DOT_SEGMENTS and _KEY_PATTERN.fullmatch(key) is not None


def _check_state_document(
    document: SimulationSessionDocument, context: _ErrorContext, status_code: int
) -> SimulationSessionDocument:
    """Check that the document is the one that the request names, and return it as the public model."""
    if document.collection != context.collection:
        raise InvalidResponseError(context.route, status_code, reason="the document is in another collection")
    if context.key is not None and document.key != context.key:
        raise InvalidResponseError(context.route, status_code, reason="the document has another key")
    if not _is_valid_key(document.key):
        raise InvalidResponseError(context.route, status_code, reason="the document key is not a valid key")
    return SimulationSessionDocument.model_validate(document.model_dump())


def _state_document_from_response(
    response: httpx.Response, request: _StateRequest, expected: tuple[int, ...]
) -> SimulationSessionDocument:
    context = request.context
    _check_ok(response, context, expected)
    wire = _parse(_SimulationSessionDocumentWire, response, context.route)
    return _check_state_document(wire, context, response.status_code)


def _state_page_from_response(response: httpx.Response, request: _StateRequest) -> SimulationSessionDocumentPage:
    context = request.context
    _check_ok(response, context)
    wire = _parse(_SimulationSessionDocumentPageWire, response, context.route)
    documents = [_check_state_document(document, context, response.status_code) for document in wire.documents]
    if wire.next_starting_after is not None and not _is_valid_key(wire.next_starting_after):
        raise InvalidResponseError(context.route, response.status_code, reason="next_starting_after is not a valid key")
    return SimulationSessionDocumentPage(documents=documents, next_starting_after=wire.next_starting_after)


def list_state_documents(
    session: SimulationSession, /, *, collection: str, limit: int | None = None, starting_after: str | None = None
) -> SimulationSessionDocumentPage:
    """List one page of the documents of a state collection, in key order.

    A collection with no documents gives an empty page. To get the next page, pass ``next_starting_after`` of the page
    as ``starting_after``. The state of an ended session stays readable.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The collection: 1 to 128 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.`` and ``-``. Not ``.`` or
        ``..``.
    limit : int, optional
        The maximum number of documents on the page, from 1 to 1000. The default is the API's default, 100. A page
        also holds at most 1 MiB.
    starting_after : str, optional
        Return the documents after this key. The default is the first page.

    Returns
    -------
    SimulationSessionDocumentPage
        The documents of the page, and the ``starting_after`` value of the next page.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _list_state_request(session, collection, limit, starting_after)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENTS_ROUTE)
    return _state_page_from_response(response, request)


async def async_list_state_documents(
    session: SimulationSession, /, *, collection: str, limit: int | None = None, starting_after: str | None = None
) -> SimulationSessionDocumentPage:
    """List one page of the documents of a state collection. The async variant of :func:`list_state_documents`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The collection: 1 to 128 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.`` and ``-``. Not ``.`` or
        ``..``.
    limit : int, optional
        The maximum number of documents on the page, from 1 to 1000. The default is the API's default, 100.
    starting_after : str, optional
        Return the documents after this key. The default is the first page.

    Returns
    -------
    SimulationSessionDocumentPage
        The documents of the page, and the ``starting_after`` value of the next page.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _list_state_request(session, collection, limit, starting_after)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENTS_ROUTE)
    return _state_page_from_response(response, request)


def create_state_document(
    session: SimulationSession, /, *, collection: str, value: Mapping[str, Any], key: str | None = None
) -> SimulationSessionDocument:
    """Create a document in the session's state.

    The API stores at most 1 MiB per document. It also refuses a value with a number outside the 64-bit integer range,
    a non-zero number closer to zero than 1e-15, the character U+0000, or objects or arrays nested deeper than 64
    levels.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The collection: 1 to 128 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.`` and ``-``. Not ``.`` or
        ``..``. A collection exists when it has a document.
    value : Mapping[str, Any]
        The document's value: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at most
        64 levels of nesting.
    key : str, optional
        The document's key: 1 to 256 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.``, ``:`` and ``-``. Not
        ``.`` or ``..``. Without a key, the API generates a UUID key.

    Returns
    -------
    SimulationSessionDocument
        The new document, with its key and version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the collection has a document with this key, the session has ended, or the write would put the session's
        state over its quota of 10 MiB or 10,000 documents.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the value.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _create_state_request(session, collection, value, key)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENTS_ROUTE)
    return _state_document_from_response(response, request, (201,))


async def async_create_state_document(
    session: SimulationSession, /, *, collection: str, value: Mapping[str, Any], key: str | None = None
) -> SimulationSessionDocument:
    """Create a document in the session's state. The async variant of :func:`create_state_document`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The collection: 1 to 128 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.`` and ``-``. Not ``.`` or
        ``..``.
    value : Mapping[str, Any]
        The document's value: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at most
        64 levels of nesting. At most 1 MiB.
    key : str, optional
        The document's key: 1 to 256 characters from ``A-Z``, ``a-z``, ``0-9``, ``_``, ``.``, ``:`` and ``-``. Not
        ``.`` or ``..``. Without a key, the API generates a UUID key.

    Returns
    -------
    SimulationSessionDocument
        The new document, with its key and version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the collection has a document with this key, the session has ended, or the write would put the session's
        state over its quota of 10 MiB or 10,000 documents.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the value.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _create_state_request(session, collection, value, key)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENTS_ROUTE)
    return _state_document_from_response(response, request, (201,))


def get_state_document(session: SimulationSession, /, *, collection: str, key: str) -> SimulationSessionDocument:
    """Read a document of the session's state. The state of an ended session stays readable.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.

    Returns
    -------
    SimulationSessionDocument
        The document, with its current version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _get_state_request(session, collection, key)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200,))


async def async_get_state_document(
    session: SimulationSession, /, *, collection: str, key: str
) -> SimulationSessionDocument:
    """Read a document of the session's state. The async variant of :func:`get_state_document`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.

    Returns
    -------
    SimulationSessionDocument
        The document, with its current version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _get_state_request(session, collection, key)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200,))


def put_state_document(
    session: SimulationSession, /, *, collection: str, key: str, value: Mapping[str, Any], if_version: int | None = None
) -> SimulationSessionDocument:
    """Create or replace a document of the session's state.

    Without ``if_version``, the last write wins. With ``if_version``, the API replaces the document only while it has
    that version, and a missing document raises ``PreconditionFailedError``. The value rules of
    :func:`create_state_document` apply.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The document's collection. The rules of :func:`create_state_document` apply.
    key : str
        The document's key. The rules of :func:`create_state_document` apply.
    value : Mapping[str, Any]
        The document's new value: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at
        most 64 levels of nesting. At most 1 MiB.
    if_version : int, optional
        The version that the document must have, from :attr:`SimulationSessionDocument.version`.

    Returns
    -------
    SimulationSessionDocument
        The document, with its new version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    PreconditionFailedError
        If ``if_version`` is set, and the document does not exist or has another version.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the session has ended, or the write would put the session's state over its quota.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the value.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _put_state_request(session, collection, key, value, if_version)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200, 201))


async def async_put_state_document(
    session: SimulationSession, /, *, collection: str, key: str, value: Mapping[str, Any], if_version: int | None = None
) -> SimulationSessionDocument:
    """Create or replace a document of the session's state. The async variant of :func:`put_state_document`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The document's collection. The rules of :func:`create_state_document` apply.
    key : str
        The document's key. The rules of :func:`create_state_document` apply.
    value : Mapping[str, Any]
        The document's new value: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at
        most 64 levels of nesting. At most 1 MiB.
    if_version : int, optional
        The version that the document must have. With it, a missing document raises ``PreconditionFailedError``.

    Returns
    -------
    SimulationSessionDocument
        The document, with its new version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    PreconditionFailedError
        If ``if_version`` is set, and the document does not exist or has another version.
    NotFoundError
        If the session or the run does not exist.
    ConflictError
        If the session has ended, or the write would put the session's state over its quota.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the value.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _put_state_request(session, collection, key, value, if_version)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200, 201))


def patch_state_document(
    session: SimulationSession, /, *, collection: str, key: str, patch: Mapping[str, Any], if_version: int | None = None
) -> SimulationSessionDocument:
    """Update a document of the session's state with a JSON Merge Patch (RFC 7396).

    A ``None`` member of ``patch`` deletes the name. A mapping member merges into the old value. Any other member, a
    list too, replaces the old value. The value rules of :func:`create_state_document` apply to ``patch`` and to the
    result.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.
    patch : Mapping[str, Any]
        The merge patch: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at most 64
        levels of nesting.
    if_version : int, optional
        The version that the document must have, from :attr:`SimulationSessionDocument.version`.

    Returns
    -------
    SimulationSessionDocument
        The document, with its new value and version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    PreconditionFailedError
        If the document does not have the version ``if_version``.
    ConflictError
        If the session has ended, or the write would put the session's state over its quota.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the patch or the result.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _patch_state_request(session, collection, key, patch, if_version)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200,))


async def async_patch_state_document(
    session: SimulationSession, /, *, collection: str, key: str, patch: Mapping[str, Any], if_version: int | None = None
) -> SimulationSessionDocument:
    """Update a document with a JSON Merge Patch (RFC 7396). The async variant of :func:`patch_state_document`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.
    patch : Mapping[str, Any]
        The merge patch: a JSON object with ``str`` keys at every level, no NaN or infinite number, and at most 64
        levels of nesting.
    if_version : int, optional
        The version that the document must have, from :attr:`SimulationSessionDocument.version`.

    Returns
    -------
    SimulationSessionDocument
        The document, with its new value and version.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    PreconditionFailedError
        If the document does not have the version ``if_version``.
    ConflictError
        If the session has ended, or the write would put the session's state over its quota.
    BadRequestError
        If the document would be larger than 1 MiB, or the API rejects the patch or the result.
    InvalidResponseError
        If the response does not match the API contract.
    SplunkAOAPIError
        For other API failures.
    """
    request = _patch_state_request(session, collection, key, patch, if_version)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    return _state_document_from_response(response, request, (200,))


def delete_state_document(
    session: SimulationSession, /, *, collection: str, key: str, if_version: int | None = None
) -> None:
    """Delete a document of the session's state.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.
    if_version : int, optional
        The version that the document must have, from :attr:`SimulationSessionDocument.version`.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    PreconditionFailedError
        If the document does not have the version ``if_version``.
    ConflictError
        If the session has ended.
    InvalidResponseError
        If the API returns a success status other than HTTP 204.
    SplunkAOAPIError
        For other API failures.
    """
    request = _delete_state_request(session, collection, key, if_version)
    response = _send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    _check_ok(response, request.context, (204,))


async def async_delete_state_document(
    session: SimulationSession, /, *, collection: str, key: str, if_version: int | None = None
) -> None:
    """Delete a document of the session's state. The async variant of :func:`delete_state_document`.

    Parameters
    ----------
    session : SimulationSession
        The session that :func:`async_start_session` returned.
    collection : str
        The document's collection.
    key : str
        The document's key.
    if_version : int, optional
        The version that the document must have, from :attr:`SimulationSessionDocument.version`.

    Raises
    ------
    ValueError
        If an argument has the wrong type or an invalid value, or the project or scenario ID of ``session`` is not a
        version 4 UUID. The SDK sends no request.
    NotFoundError
        If the document, the session or the run does not exist.
    PreconditionFailedError
        If the document does not have the version ``if_version``.
    ConflictError
        If the session has ended.
    InvalidResponseError
        If the API returns a success status other than HTTP 204.
    SplunkAOAPIError
        For other API failures.
    """
    request = _delete_state_request(session, collection, key, if_version)
    response = await _async_send(_api_client(), request.kwargs, _STATE_DOCUMENT_ROUTE)
    _check_ok(response, request.context, (204,))
