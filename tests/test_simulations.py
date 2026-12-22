import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Generator
from functools import partial
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid1, uuid4

import httpx
import pytest
from opentelemetry import baggage
from opentelemetry import context as otel_context
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr, ValidationError
from respx import MockRouter
from test_support.config import fast_config_validation

from splunk_ao import get_agent_control_target, log, simulation_context, simulations, splunk_ao_context
from splunk_ao.config import O11yApiClient, SplunkAOConfig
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
from splunk_ao.exporter import build_span_sink
from splunk_ao.logger import logger as logger_module
from splunk_ao.otel import SplunkAOSpanProcessor
from splunk_ao.schema.content_blocks import DataContentBlock
from splunk_ao.schema.message import LoggedMessage, Message
from splunk_ao.session_context import get_effective_session_id, get_session_selection
from splunk_ao.simulations import (
    BooleanToolResult,
    GeneratedMessage,
    NumberToolResult,
    ObjectToolResult,
    SimulationRun,
    SimulationSession,
    StartedVia,
    StringToolResult,
)

BASE_URL = "http://fake.test:8088"
PROJECT_ID = UUID("6f1b5b1e-58a8-4f43-9d43-1f6b2f4b8c01")
OTHER_PROJECT_ID = UUID("0c3f6c0e-2d4b-4a39-8f7e-6d0f5d3b2a02")
SCENARIO_ID = UUID("9a6d2f3c-7b1e-4c55-a0d8-3e2f1b4c5d03")
OTHER_SCENARIO_ID = UUID("1e2d3c4b-5a69-4788-9a0b-c1d2e3f4a504")
RUN_ID = UUID("2b3c4d5e-6f70-4182-93a4-b5c6d7e8f905")
SESSION_ID = UUID("3c4d5e6f-7081-4293-a4b5-c6d7e8f90a06")
AGENT_STREAM_ID = UUID("10b73cb0-e3d9-4aca-a8da-e1d981550773")

PROJECTS_URL = f"{BASE_URL}/projects"
QUERY_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/query"
RUNS_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/{SCENARIO_ID}/runs"
OTHER_RUNS_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/{OTHER_SCENARIO_ID}/runs"
OTHER_PROJECT_QUERY_URL = f"{BASE_URL}/projects/{OTHER_PROJECT_ID}/scenarios/query"
OTHER_PROJECT_RUNS_URL = f"{BASE_URL}/projects/{OTHER_PROJECT_ID}/scenarios/{OTHER_SCENARIO_ID}/runs"
SESSIONS_URL = f"{RUNS_URL}/{RUN_ID}/sessions"
MESSAGES_URL = f"{SESSIONS_URL}/{SESSION_ID}/messages"
TOOL_CALLS_URL = f"{SESSIONS_URL}/{SESSION_ID}/tool_calls"
RUN_END_URL = f"{RUNS_URL}/{RUN_ID}/end"
SESSION_END_URL = f"{SESSIONS_URL}/{SESSION_ID}/end"
ENDED_AT = "2026-12-16T21:00:00Z"

RUN = SimulationRun(
    project_id=PROJECT_ID,
    project_name="Support",
    scenario_id=SCENARIO_ID,
    scenario_name="Refund request",
    simulation_run_id=RUN_ID,
    actor_brief_count=2,
    agent_stream_id=AGENT_STREAM_ID,
    agent_stream_name="simulation-scenario-refund-request",
)
SESSION = SimulationSession(simulation_session_id=SESSION_ID, **RUN.model_dump(exclude={"actor_brief_count"}))
TOOL_CALL = {"id": "call-1", "function": {"name": "lookup_order", "arguments": '{"id": 7}'}}


def _run_body(
    run_id: UUID = RUN_ID,
    actor_brief_count: object = 2,
    *,
    project_id: UUID = PROJECT_ID,
    scenario_id: UUID = SCENARIO_ID,
) -> dict[str, Any]:
    return RUN.model_dump(mode="json") | {
        "simulation_run_id": str(run_id),
        "actor_brief_count": actor_brief_count,
        "project_id": str(project_id),
        "scenario_id": str(scenario_id),
    }


def _projects_body(*project_ids: UUID) -> list[dict[str, Any]]:
    return [{"id": str(project_id), "name": "my-project"} for project_id in project_ids]


def _scenarios_body(*scenarios: tuple[UUID, str]) -> dict[str, Any]:
    return {"scenarios": [{"id": str(scenario_id), "name": name} for scenario_id, name in scenarios]}


def _message_body(content: object = "Hi", *, conversation_ended: object = False) -> dict[str, Any]:
    return {"message": {"role": "user", "content": content}, "conversation_ended": conversation_ended}


def _end_body(ended_id: UUID, status: object = "ended", **extra: object) -> dict[str, Any]:
    # The run's end response has sessions_ended. The session end ignores it.
    return {"id": str(ended_id), "status": status, "ended_at": ENDED_AT, "sessions_ended": 2, **extra}


def _end_body_without(ended_id: UUID, field: str) -> dict[str, Any]:
    return {key: value for key, value in _end_body(ended_id).items() if key != field}


def _error(status_code: int, error_code: int | None = None, detail: object = "Request failed.") -> httpx.Response:
    body: dict[str, Any] = {"detail": detail}
    if error_code is not None:
        body["standard_error"] = {"error_code": error_code}
    return httpx.Response(status_code, json=body)


def _sent_json(route: Any, index: int = -1) -> Any:
    return json.loads(route.calls[index].request.content)


def _mock_names(respx_mock: MockRouter) -> Any:
    """Mock a scenario query that finds "Refund request", and a run start for it. Return the query route."""
    query = respx_mock.post(QUERY_URL).mock(
        return_value=httpx.Response(200, json=_scenarios_body((SCENARIO_ID, "Refund request")))
    )
    respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))
    return query


def _mock_stale_scenario(respx_mock: MockRouter) -> Any:
    """Mock a scenario that is recreated after the first run starts. Return the route for the new scenario's runs."""
    respx_mock.post(QUERY_URL).mock(
        side_effect=[
            httpx.Response(200, json=_scenarios_body((SCENARIO_ID, "Refund request"))),
            httpx.Response(200, json=_scenarios_body((OTHER_SCENARIO_ID, "Refund request"))),
        ]
    )
    respx_mock.post(RUNS_URL).mock(
        side_effect=[httpx.Response(200, json=_run_body()), _error(404, simulations._SCENARIO_NOT_FOUND)]
    )
    return respx_mock.post(OTHER_RUNS_URL).mock(
        return_value=httpx.Response(200, json=_run_body(scenario_id=OTHER_SCENARIO_ID))
    )


def _mock_stale_project(respx_mock: MockRouter, projects: Any) -> Any:
    """Mock a project that is recreated after the first run starts. Return the route for the new project's runs."""
    projects.side_effect = [
        httpx.Response(200, json=_projects_body(PROJECT_ID)),
        httpx.Response(200, json=_projects_body(OTHER_PROJECT_ID)),
    ]
    respx_mock.post(QUERY_URL).mock(
        side_effect=[
            httpx.Response(200, json=_scenarios_body((SCENARIO_ID, "Refund request"))),
            _error(404, simulations._PROJECT_NOT_FOUND),
        ]
    )
    respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))
    respx_mock.post(OTHER_PROJECT_QUERY_URL).mock(
        return_value=httpx.Response(200, json=_scenarios_body((OTHER_SCENARIO_ID, "Other")))
    )
    return respx_mock.post(OTHER_PROJECT_RUNS_URL).mock(
        return_value=httpx.Response(200, json=_run_body(project_id=OTHER_PROJECT_ID, scenario_id=OTHER_SCENARIO_ID))
    )


ResponseFactory = Callable[[], httpx.Response]

# Each case is a response factory, the expected error type and a regex for the error text. The sync and async tests
# share the cases.
START_RUN_ERROR_CASES = [
    pytest.param(
        partial(_error, 404, simulations._FEATURE_DISABLED),
        NotFoundError,
        "Simulations are not enabled",
        id="feature-disabled",
    ),
    pytest.param(
        partial(_error, 404, simulations._PROJECT_NOT_FOUND),
        NotFoundError,
        f"Project {PROJECT_ID} was not found",
        id="project-not-found",
    ),
    pytest.param(
        partial(_error, 404, simulations._SCENARIO_NOT_FOUND),
        NotFoundError,
        f"Scenario {SCENARIO_ID} was not found",
        id="scenario-not-found",
    ),
    pytest.param(partial(_error, 404), NotFoundError, "did not find a resource", id="not-found-without-code"),
    pytest.param(
        partial(_error, 422, simulations._SCENARIO_HAS_NO_BRIEFS),
        BadRequestError,
        f"Scenario {SCENARIO_ID} has no actor briefs",
        id="scenario-has-no-briefs",
    ),
    pytest.param(partial(_error, 422), BadRequestError, r"rejected the request to \S+/runs\.", id="422-without-code"),
    pytest.param(
        partial(_error, 400, detail="Bad filter."),
        BadRequestError,
        r"rejected the request to \S+/runs\.",
        id="bad-request",
    ),
    pytest.param(partial(_error, 401), AuthenticationError, "SPLUNK_AO_API_KEY", id="unauthorized"),
    pytest.param(partial(_error, 403), ForbiddenError, "create simulation runs", id="forbidden"),
    pytest.param(partial(_error, 409), ConflictError, "conflicts with the current state", id="conflict"),
    pytest.param(partial(_error, 429), RateLimitError, "Rate limit", id="rate-limited"),
    pytest.param(partial(_error, 503), ServerError, "failed to process", id="server-error"),
    pytest.param(partial(_error, 418), SplunkAOAPIError, "unexpected status", id="unexpected-status"),
    pytest.param(partial(httpx.Response, 204), InvalidResponseError, "HTTP 200 only", id="unexpected-success-status"),
]

START_SESSION_ERROR_CASES = [
    pytest.param(
        partial(_error, 409, simulations._RUN_ENDED),
        ConflictError,
        f"Simulation run {RUN_ID} has ended",
        id="run-ended",
    ),
    pytest.param(
        partial(_error, 404, simulations._RUN_NOT_FOUND),
        NotFoundError,
        f"Simulation run {RUN_ID} was not found",
        id="run-not-found",
    ),
    pytest.param(
        partial(_error, 422, simulations._BRIEF_NOT_IN_RUN),
        BadRequestError,
        "not part of simulation run",
        id="brief-not-in-run",
    ),
    pytest.param(
        partial(_error, 422, simulations._RUN_HAS_NO_BRIEFS),
        BadRequestError,
        f"Simulation run {RUN_ID} has no actor briefs",
        id="run-has-no-briefs",
    ),
    pytest.param(
        partial(_error, 404, simulations._BRIEF_NOT_FOUND),
        NotFoundError,
        "did not find a resource",
        id="brief-not-found-without-session",
    ),
]

GENERATE_MESSAGE_ERROR_CASES = [
    pytest.param(
        partial(_error, 409, simulations._RUN_ENDED_FOR_MESSAGES),
        ConflictError,
        f"Simulation run {RUN_ID} has ended. Start a new run.",
        id="run-ended",
    ),
    pytest.param(
        partial(_error, 409, simulations._SESSION_ENDED),
        ConflictError,
        f"Simulation session {SESSION_ID} has ended. Start a new session.",
        id="session-ended",
    ),
    pytest.param(
        partial(_error, 404, simulations._RUN_NOT_FOUND),
        NotFoundError,
        f"Simulation run {RUN_ID} was not found",
        id="run-not-found",
    ),
    pytest.param(
        partial(_error, 404, simulations._SESSION_NOT_FOUND),
        NotFoundError,
        f"Simulation session {SESSION_ID} was not found",
        id="session-not-found-after-retries",
    ),
    pytest.param(
        partial(_error, 404, simulations._BRIEF_NOT_FOUND),
        NotFoundError,
        f"actor brief of simulation session {SESSION_ID} is no longer in scenario {SCENARIO_ID}. Start a new run.",
        id="brief-not-found",
    ),
    pytest.param(
        partial(_error, 422, 7015, detail="The selected model integration is unavailable to the simulation request."),
        BadRequestError,
        f"model integration that scenario {SCENARIO_ID} selects is not available to you",
        id="forwarded-runners-error",
    ),
    pytest.param(
        partial(_error, 502, 7003, detail="Could not connect to the simulation actor service."),
        ServerError,
        r"could not connect to the simulation service for \S+/messages\. Retry later\.",
        id="actor-unreachable",
    ),
    pytest.param(
        partial(_error, 504, 7004, detail="Actor inference timed out."),
        ServerError,
        r"simulation service timed out for \S+/messages\. Retry the request\.",
        id="actor-timed-out",
    ),
    pytest.param(
        partial(_error, 502, 7005, detail="The simulation actor service returned an unexpected response."),
        ServerError,
        r"simulation service returned an unexpected response for \S+/messages\.",
        id="actor-unexpected-response",
    ),
    pytest.param(
        partial(_error, 503, detail="Internal details."),
        ServerError,
        r"failed to process the request to \S+/messages\. \(HTTP 503\)$",
        id="server-error-without-code-omits-detail",
    ),
]

# Error bodies whose fields echo private content. The error text must hold none of them.
SENSITIVE_ERROR_BODIES = [
    pytest.param(400, {"detail": "SECRET"}, id="400-detail"),
    pytest.param(404, {"detail": "SECRET", "standard_error": {"error_code": 1}}, id="404-unknown-code"),
    pytest.param(409, {"detail": "SECRET"}, id="409-detail"),
    pytest.param(422, {"detail": "SECRET"}, id="422-string-detail"),
    pytest.param(
        422,
        {"detail": [{"loc": ["body", "SECRET LOCATION"], "msg": "SECRET MESSAGE", "input": "SECRET INPUT"}]},
        id="422-validation-errors",
    ),
    pytest.param(422, {"detail": "SECRET", "standard_error": {"error_code": 7015}}, id="422-forwarded-code"),
    pytest.param(504, {"detail": "SECRET", "standard_error": {"error_code": 7004}}, id="504-forwarded-code"),
    pytest.param(500, {"detail": "SECRET", "echo": "SECRET"}, id="500-detail"),
]

INVALID_START_RUN_ARGUMENTS = [
    pytest.param(
        {"project_id": uuid1(), "scenario_id": SCENARIO_ID}, "project_id must be a version 4 UUID", id="project-id-v1"
    ),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": str(uuid1())},
        "scenario_id must be a version 4 UUID",
        id="scenario-id-v1",
    ),
    pytest.param(
        {"project_id": PROJECT_ID, "project_name": "p", "scenario_id": SCENARIO_ID}, "not both", id="both-ids"
    ),
    pytest.param({"project_id": PROJECT_ID}, "exactly one", id="no-scenario"),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": SCENARIO_ID, "scenario_name": "s"}, "exactly one", id="two-scenarios"
    ),
    pytest.param({"project_id": "x", "scenario_id": SCENARIO_ID}, "project_id must be a UUID", id="bad-project-id"),
    pytest.param({"project_id": PROJECT_ID, "scenario_id": 42}, "must be a UUID or a str", id="scenario-id-type"),
    pytest.param(
        {"project_name": 42, "scenario_id": SCENARIO_ID}, "project_name must be a str", id="project-name-type"
    ),
    pytest.param(
        {"project_name": "  ", "scenario_id": SCENARIO_ID}, "project_name must not be blank", id="blank-project-name"
    ),
    pytest.param({"project_id": PROJECT_ID, "scenario_name": "   "}, "1 to 128", id="blank-scenario-name"),
    pytest.param({"project_id": PROJECT_ID, "scenario_name": "s" * 129}, "1 to 128", id="long-scenario-name"),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": SCENARIO_ID, "agent_version": "  "}, "blank", id="blank-agent-version"
    ),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": SCENARIO_ID, "agent_version": "v" * 129},
        "128",
        id="long-agent-version",
    ),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": SCENARIO_ID, "agent_version": 1},
        "agent_version must be a str",
        id="agent-version-type",
    ),
    pytest.param(
        {"project_id": PROJECT_ID, "scenario_id": SCENARIO_ID, "started_via": "cron"}, "cron", id="unknown-started-via"
    ),
]

INVALID_MESSAGES = [
    pytest.param("hello", "sequence of Message", id="str"),
    pytest.param(None, "sequence of Message", id="none"),
    pytest.param(["hello"], r"messages\[0\] must be a Message", id="item-type"),
    pytest.param([Message(role="user", content="x")] * 1001, "at most 1000 items", id="too-many"),
    pytest.param([Message(role="user", content="x" * (4 * 1024 * 1024))], "at most 4194304 bytes", id="too-large"),
    pytest.param(
        [LoggedMessage(role="user", content=[DataContentBlock(modality="image", url="https://example.test/a")])],
        r"messages\[0\] is not a valid simulation message",
        id="ingest-content-block",
    ),
]

MESSAGE_CONTRACT_VIOLATIONS = [
    pytest.param(_message_body(""), "no content", id="empty-string-before-end"),
    pytest.param(_message_body([]), "no content", id="empty-list-before-end"),
    pytest.param(
        {"message": {"role": "user", "content": None, "tool_calls": [TOOL_CALL]}, "conversation_ended": True},
        "message: content_required",
        id="null-content-with-tool-calls",
    ),
    pytest.param(
        {"message": {"role": "user", "tool_calls": [TOOL_CALL]}, "conversation_ended": True},
        "message: content_required",
        id="missing-content-with-tool-calls",
    ),
    pytest.param({"message": None, "conversation_ended": True}, r"\(message: ", id="null-message"),
    pytest.param(_message_body(conversation_ended="false"), "conversation_ended: bool_type", id="string-flag"),
    pytest.param(
        {"message": {"role": "robot", "content": "Hi"}, "conversation_ended": False},
        "message.role: enum",
        id="unknown-role",
    ),
]

TOOL_RESULT_CASES = [
    pytest.param(
        {"return_type": "string", "return_value": "a\nb"},
        StringToolResult(return_type="string", return_value="a\nb"),
        id="string",
    ),
    pytest.param(
        {"return_type": "boolean", "return_value": False},
        BooleanToolResult(return_type="boolean", return_value=False),
        id="boolean",
    ),
    pytest.param(
        {"return_type": "number", "return_value": 3}, NumberToolResult(return_type="number", return_value=3), id="int"
    ),
    pytest.param(
        {"return_type": "number", "return_value": 2.5},
        NumberToolResult(return_type="number", return_value=2.5),
        id="float",
    ),
    pytest.param(
        {"return_type": "object", "return_value": {"status": "shipped"}},
        ObjectToolResult(return_type="object", return_value={"status": "shipped"}),
        id="object",
    ),
]

TOOL_RESULT_CONTRACT_VIOLATIONS = [
    pytest.param({"return_type": "number", "return_value": True}, id="bool-as-number"),
    pytest.param({"return_type": "string", "return_value": 5}, id="number-as-string"),
    pytest.param({"return_type": "list", "return_value": []}, id="unknown-type"),
    pytest.param({"return_value": "missing type"}, id="missing-type"),
]

INVALID_TOOL_CALL_ARGUMENTS = [
    pytest.param({"tool_name": " "}, "tool_name must have 1 to 128", id="blank-name"),
    pytest.param({"tool_name": "t" * 129}, "tool_name must have 1 to 128", id="long-name"),
    pytest.param({"tool_name": 3}, "tool_name must be a str", id="name-type"),
    pytest.param({"tool_name": "t", "arguments": [1]}, "arguments must be a mapping", id="arguments-type"),
    pytest.param({"tool_name": "t", "arguments": {1: "x"}}, "str keys", id="non-str-key"),
    pytest.param({"tool_name": "t", "arguments": {"x": float("nan")}}, "JSON-serializable", id="nan"),
    pytest.param({"tool_name": "t", "arguments": {"x": object()}}, "JSON-serializable", id="not-json"),
    pytest.param({"tool_name": "t", "arguments": {"x": "y" * (64 * 1024)}}, "at most 65536 bytes", id="too-large"),
    pytest.param(
        {"tool_name": "t", "arguments": {"x": "é" * (11 * 1024)}},
        "at most 65536 bytes",
        id="too-large-after-ascii-escaping",
    ),
]


END_RUN_ERROR_CASES = [
    pytest.param(
        partial(_error, 404, simulations._RUN_NOT_FOUND),
        NotFoundError,
        f"Simulation run {RUN_ID} was not found in scenario {SCENARIO_ID}",
        id="run-not-found",
    ),
    pytest.param(
        partial(_error, 404, simulations._PROJECT_NOT_FOUND),
        NotFoundError,
        f"Project {PROJECT_ID} was not found",
        id="project-not-found",
    ),
    pytest.param(
        partial(_error, 404, simulations._FEATURE_DISABLED),
        NotFoundError,
        "Simulations are not enabled",
        id="feature-disabled",
    ),
    pytest.param(
        partial(_error, 403), ForbiddenError, f"create simulation runs in project {PROJECT_ID}", id="forbidden"
    ),
    pytest.param(partial(_error, 503), ServerError, r"failed to process the request to \S+/end\.", id="server-error"),
    pytest.param(partial(httpx.Response, 204), InvalidResponseError, "HTTP 200 only", id="unexpected-success-status"),
]

END_SESSION_ERROR_CASES = [
    pytest.param(
        partial(_error, 404, simulations._SESSION_NOT_FOUND),
        NotFoundError,
        f"Simulation session {SESSION_ID} was not found in run {RUN_ID}",
        id="session-not-found-after-retries",
    ),
    pytest.param(
        partial(_error, 404, simulations._RUN_NOT_FOUND),
        NotFoundError,
        f"Simulation run {RUN_ID} was not found",
        id="run-not-found",
    ),
    pytest.param(partial(_error, 403), ForbiddenError, "create simulation runs", id="forbidden"),
    pytest.param(partial(_error, 503), ServerError, r"failed to process the request to \S+/end\.", id="server-error"),
]

# Each case builds a success body from the ID that the call ends, and gives a regex for the error text.
END_CONTRACT_VIOLATIONS = [
    pytest.param(lambda ended_id: _end_body(ended_id, "running"), 'the status is not "ended"', id="not-ended"),
    pytest.param(lambda ended_id: _end_body(uuid4()), "the end state is for another ID", id="other-id"),
    pytest.param(lambda ended_id: _end_body(ended_id, None), "status: string_type", id="null-status"),
    pytest.param(lambda ended_id: _end_body_without(ended_id, "ended_at"), "ended_at: missing", id="missing-ended-at"),
]

# Each case is a run end body that breaks the contract for sessions_ended, and a regex for the error text.
END_RUN_CONTRACT_VIOLATIONS = [
    pytest.param(_end_body_without(RUN_ID, "sessions_ended"), "sessions_ended: missing", id="missing"),
    pytest.param(_end_body(RUN_ID, sessions_ended=None), "sessions_ended: int_type", id="null"),
    pytest.param(_end_body(RUN_ID, sessions_ended="2"), "sessions_ended: int_type", id="as-string"),
    pytest.param(_end_body(RUN_ID, sessions_ended=-1), "sessions_ended: greater_than_equal", id="negative"),
]

# Each case is the end URL, the call and the ID that the call ends.
END_CALLS = [
    pytest.param(RUN_END_URL, partial(simulations.end_run, RUN), RUN_ID, id="end-run"),
    pytest.param(SESSION_END_URL, partial(simulations.end_session, SESSION), SESSION_ID, id="end-session"),
]
ASYNC_END_CALLS = [
    pytest.param(RUN_END_URL, partial(simulations.async_end_run, RUN), RUN_ID, id="async-end-run"),
    pytest.param(SESSION_END_URL, partial(simulations.async_end_session, SESSION), SESSION_ID, id="async-end-session"),
]


@pytest.fixture(autouse=True)
def isolated_simulation_state(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    # Given: session retries that do not sleep. Each test gets a new configuration, so the name caches start empty.
    monkeypatch.setattr(simulations, "SESSION_LOOKUP_RETRY_DELAYS_SECONDS", (0.0, 0.0, 0.0))
    yield


@pytest.fixture
def projects(respx_mock: MockRouter) -> Any:
    """Mock a project name lookup that finds PROJECT_ID. Return the route."""
    return respx_mock.get(PROJECTS_URL).mock(return_value=httpx.Response(200, json=_projects_body(PROJECT_ID)))


@pytest.fixture
def o11y_telemetry(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ("SPLUNK_AO_API_KEY", "SPLUNK_AO_API_URL", "SPLUNK_AO_CONSOLE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("SPLUNK_AO_REALM", "us1")
    monkeypatch.setenv("SPLUNK_AO_O11Y_TOKEN", "test-token")


class TestStartRun:
    def test_start_run_with_ids_sends_documented_request(self, respx_mock: MockRouter) -> None:
        # Given: a scenario that has two actor briefs
        route = respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts with explicit IDs
        run = simulations.start_run(
            project_id=str(PROJECT_ID), scenario_id=SCENARIO_ID, agent_version="v1.2", started_via=StartedVia.CI
        )

        # Then: the request has the documented body, and the run carries every ID
        assert _sent_json(route) == {"agent_version": "v1.2", "started_via": "ci"}
        assert run == RUN

    def test_start_run_passes_scenario_destination_to_session(self, respx_mock: MockRouter) -> None:
        # Given: the run response names its owning project, scenario and agent stream
        routing = {
            "project_id": str(PROJECT_ID),
            "project_name": "Support",
            "scenario_id": str(SCENARIO_ID),
            "scenario_name": "Refund request",
            "agent_stream_id": str(AGENT_STREAM_ID),
            "agent_stream_name": "simulation-scenario-refund-request",
        }
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json={**_run_body(), **routing}))
        respx_mock.post(SESSIONS_URL).mock(
            return_value=httpx.Response(200, json={"simulation_session_id": str(SESSION_ID)})
        )

        # When: a run and a session start
        run = simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        session = simulations.start_session(run)

        # Then: both public objects expose the same destination
        assert run.model_dump(mode="json", include=set(routing)) == routing
        assert session.model_dump(mode="json", include=set(routing)) == routing

    @pytest.mark.parametrize("field", ["project_id", "scenario_id"])
    def test_start_run_rejects_mismatched_scope(self, respx_mock: MockRouter, field: str) -> None:
        # Given: a run response whose route and body disagree on the owner
        response = {**_run_body(), field: str(OTHER_SCENARIO_ID)}
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=response))

        # When / Then: the SDK rejects the inconsistent destination
        with pytest.raises(InvalidResponseError, match="project or scenario ID does not match"):
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)

    def test_run_and_session_ids_of_any_uuid_version_are_accepted(self, respx_mock: MockRouter) -> None:
        # Given: version 4 project and scenario IDs, and version 1 run and session IDs
        project_id, scenario_id, run_id, session_id = uuid4(), uuid4(), uuid1(), uuid1()
        runs_url = f"{BASE_URL}/projects/{project_id}/scenarios/{scenario_id}/runs"
        respx_mock.post(runs_url).mock(
            return_value=httpx.Response(
                200, json=_run_body(run_id=run_id, project_id=project_id, scenario_id=scenario_id)
            )
        )
        respx_mock.post(f"{runs_url}/{run_id}/sessions").mock(
            return_value=httpx.Response(200, json={"simulation_session_id": str(session_id)})
        )
        respx_mock.post(f"{runs_url}/{run_id}/sessions/{session_id}/messages").mock(
            return_value=httpx.Response(200, json=_message_body())
        )
        respx_mock.post(f"{runs_url}/{run_id}/sessions/{session_id}/end").mock(
            return_value=httpx.Response(200, json=_end_body(session_id))
        )
        respx_mock.post(f"{runs_url}/{run_id}/end").mock(return_value=httpx.Response(200, json=_end_body(run_id)))

        # When: a run and a session start, the session generates a message, and the session and the run end
        run = simulations.start_run(project_id=str(project_id), scenario_id=scenario_id)
        session = simulations.start_session(run)
        simulations.generate_message(session, messages=[])
        simulations.end_session(session)
        simulations.end_run(run)

        # Then: the SDK sends and returns each ID unchanged
        assert (run.project_id, run.scenario_id, run.simulation_run_id) == (project_id, scenario_id, run_id)
        assert session.simulation_session_id == session_id

    def test_project_id_from_environment_must_be_version_4(
        self, respx_mock: MockRouter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: a version 1 SPLUNK_AO_PROJECT_ID, and the requests sent so far
        monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", str(uuid1()))
        sent_before = len(respx_mock.calls)

        # When / Then: the run fails locally, without a request
        with pytest.raises(ValueError, match="SPLUNK_AO_PROJECT_ID must be a version 4 UUID"):
            simulations.start_run(scenario_id=SCENARIO_ID)
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.parametrize("field", ["project_id", "scenario_id"])
    @pytest.mark.parametrize(
        "call",
        [
            pytest.param(lambda run, session: simulations.start_session(run), id="start-session"),
            pytest.param(
                lambda run, session: simulations.generate_message(session, messages=[]), id="generate-message"
            ),
            pytest.param(
                lambda run, session: simulations.simulate_tool_call(session, tool_name="ping"), id="simulate-tool-call"
            ),
            pytest.param(lambda run, session: simulations.end_session(session), id="end-session"),
            pytest.param(lambda run, session: simulations.end_run(run), id="end-run"),
        ],
    )
    def test_session_functions_require_version_4_project_and_scenario_ids(
        self, respx_mock: MockRouter, field: str, call: Callable[[SimulationRun, SimulationSession], object]
    ) -> None:
        # Given: a run and a session whose project or scenario ID is a version 1 UUID, and the requests sent so far
        run = RUN.model_copy(update={field: uuid1()})
        session = SESSION.model_copy(update={field: uuid1()})
        sent_before = len(respx_mock.calls)

        # When / Then: the call fails locally, without a request
        with pytest.raises(ValueError, match=f"{field} must be a version 4 UUID"):
            call(run, session)
        assert len(respx_mock.calls) == sent_before

    def test_start_run_defaults_to_local_and_omits_agent_version(self, respx_mock: MockRouter) -> None:
        # Given: a scenario
        route = respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without optional arguments, and with started_via as a plain string
        simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID, started_via="local")

        # Then: each body names the local origin only, and the enum is a str enum
        assert _sent_json(route, 0) == _sent_json(route, 1) == {"started_via": "local"}
        assert str(StartedVia.LOCAL) == "local"

    def test_start_run_resolves_names_once_per_cache_ttl(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a project and a scenario that exist by name
        query = _mock_names(respx_mock)

        # When: two runs start by name, with a different case and spacing the second time
        first = simulations.start_run(project_name="my-project", scenario_name="Refund request")
        second = simulations.start_run(project_name="my-project", scenario_name="  REFUND request ")

        # Then: each name is resolved once, with a case-insensitive exact-match filter
        assert first.scenario_id == second.scenario_id == SCENARIO_ID
        assert projects.call_count == 1
        assert dict(projects.calls.last.request.url.params) == {"project_name": "my-project", "type": "gen_ai"}
        assert query.call_count == 1
        assert _sent_json(query) == {
            "filters": [{"name": "name", "operator": "eq", "value": "Refund request", "case_sensitive": False}]
        }
        assert query.calls.last.request.url.params["limit"] == "2"

    def test_start_run_resolves_names_again_after_ttl(
        self, respx_mock: MockRouter, projects: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: cached names, and a clock at the end of the TTL
        query = _mock_names(respx_mock)
        now = [1000.0]
        monkeypatch.setattr(simulations, "_now", lambda: now[0])
        simulations.start_run(project_name="my-project", scenario_name="Refund request")
        now[0] += simulations.NAME_CACHE_TTL_SECONDS

        # When: a run starts by name again
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: both names are resolved again
        assert projects.call_count == 2
        assert query.call_count == 2

    def test_changed_ttl_applies_at_next_lookup(
        self, respx_mock: MockRouter, projects: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: names cached under the default TTL
        query = _mock_names(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: the TTL changes to zero, and a run starts by name again
        monkeypatch.setattr(simulations, "NAME_CACHE_TTL_SECONDS", 0.0)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the cached entries no longer apply
        assert projects.call_count == 2
        assert query.call_count == 2

    def test_stale_cached_scenario_is_evicted_and_retried_once(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a cached scenario ID that the API no longer knows, because the scenario was recreated
        other_runs = _mock_stale_scenario(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts by the same name
        run = simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the name is resolved again, and the run starts on the new scenario
        assert run.scenario_id == OTHER_SCENARIO_ID
        assert other_runs.call_count == 1

    def test_stale_cached_project_on_scenario_query_is_evicted(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a cached project ID that the API no longer knows
        other_runs = _mock_stale_project(respx_mock, projects)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts for another scenario of the same project name
        run = simulations.start_run(project_name="my-project", scenario_name="Other")

        # Then: the project name is resolved again
        assert projects.call_count == 2
        assert run.project_id == OTHER_PROJECT_ID
        assert other_runs.call_count == 1

    def test_not_found_for_explicit_id_is_not_retried(self, respx_mock: MockRouter) -> None:
        # Given: a scenario ID that does not exist
        route = respx_mock.post(RUNS_URL).mock(return_value=_error(404, simulations._SCENARIO_NOT_FOUND))

        # When / Then: the run fails at once with a specific message
        with pytest.raises(NotFoundError, match=f"Scenario {SCENARIO_ID} was not found"):
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        assert route.call_count == 1

    def test_unknown_scenario_name_raises_and_is_not_cached(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: no scenario with the name
        query = respx_mock.post(QUERY_URL).mock(return_value=httpx.Response(200, json=_scenarios_body()))

        # When / Then: each lookup asks the API again
        for _ in range(2):
            with pytest.raises(NotFoundError, match='Scenario "Missing" was not found'):
                simulations.start_run(project_name="my-project", scenario_name="Missing")
        assert query.call_count == 2

    @pytest.mark.parametrize(
        ("scenarios", "reason"),
        [
            pytest.param(
                ((SCENARIO_ID, "Refund request"), (OTHER_SCENARIO_ID, "refund request")),
                "more than one scenario",
                id="duplicate-name",
            ),
            pytest.param(((SCENARIO_ID, "Another name"),), "another name", id="filter-mismatch"),
        ],
    )
    def test_scenario_query_contract_violations(
        self, respx_mock: MockRouter, projects: Any, scenarios: tuple[tuple[UUID, str], ...], reason: str
    ) -> None:
        # Given: a scenario query response that breaks the name filter contract
        respx_mock.post(QUERY_URL).mock(return_value=httpx.Response(200, json=_scenarios_body(*scenarios)))

        # When / Then: the lookup raises a contract error
        with pytest.raises(InvalidResponseError, match=reason):
            simulations.start_run(project_name="my-project", scenario_name="Refund request")

    def test_start_run_uses_project_from_environment(
        self, respx_mock: MockRouter, projects: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: SPLUNK_AO_PROJECT_ID in the environment
        monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", str(PROJECT_ID))
        route = respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without project arguments
        run = simulations.start_run(scenario_id=SCENARIO_ID)

        # Then: the environment project ID is used, without a name lookup
        assert run.project_id == PROJECT_ID
        assert route.call_count == 1
        assert not projects.called

    def test_start_run_uses_project_name_from_environment(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: SPLUNK_AO_PROJECT=test-project from the test configuration
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without project arguments
        simulations.start_run(scenario_id=SCENARIO_ID)

        # Then: the environment project name is resolved
        assert projects.call_count == 1
        assert projects.calls.last.request.url.params["project_name"] == "test-project"

    @pytest.mark.parametrize(("kwargs", "match"), INVALID_START_RUN_ARGUMENTS)
    def test_invalid_inputs_fail_before_any_request(
        self, respx_mock: MockRouter, kwargs: dict[str, Any], match: str
    ) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid inputs raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            simulations.start_run(**kwargs)
        assert len(respx_mock.calls) == sent_before

    def test_missing_project_raises_value_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: no project argument and no project environment variable
        monkeypatch.delenv("SPLUNK_AO_PROJECT", raising=False)
        monkeypatch.delenv("SPLUNK_AO_PROJECT_ID", raising=False)

        # When / Then: the run fails with the variables to set
        with pytest.raises(ValueError, match="SPLUNK_AO_PROJECT"):
            simulations.start_run(scenario_id=SCENARIO_ID)

    @pytest.mark.parametrize(
        ("body", "location", "error_type"),
        [
            pytest.param(_run_body(actor_brief_count="2"), "actor_brief_count", "int_type", id="count-as-string"),
            pytest.param(_run_body(actor_brief_count=-1), "actor_brief_count", "greater_than_equal", id="negative"),
            *(
                pytest.param(
                    {key: value for key, value in _run_body().items() if key != field},
                    field,
                    "missing",
                    id=f"missing-{field}",
                )
                for field in SimulationRun.model_fields
                if field != "actor_brief_count"
            ),
            pytest.param(
                _run_body() | {"agent_stream_name": 128}, "agent_stream_name", "string_type", id="name-as-int"
            ),
            pytest.param(
                _run_body() | {"agent_stream_id": "invalid"}, "agent_stream_id", "uuid_parsing", id="invalid-id"
            ),
            pytest.param(
                _run_body() | {"agent_stream_id": str(uuid1())},
                "agent_stream_id",
                "uuid_version",
                id="wrong-agent-stream-id-version",
            ),
        ],
    )
    def test_response_contract_violations_raise_invalid_response(
        self, respx_mock: MockRouter, body: dict[str, Any], location: str, error_type: str
    ) -> None:
        # Given: a success response that breaks the contract
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the error names the location and type only
        with pytest.raises(InvalidResponseError) as raised:
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        assert raised.value.errors == ((location, error_type),)
        assert raised.value.path == "/projects/{project_id}/scenarios/{scenario_id}/runs"
        assert raised.value.content == b""

    def test_response_extra_fields_are_ignored(self, respx_mock: MockRouter) -> None:
        # Given: a success response with a field that a newer API adds
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json={**_run_body(), "added": True}))

        # When: a run starts
        run = simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)

        # Then: the run is returned
        assert run == RUN

    def test_non_json_success_raises_invalid_response(self, respx_mock: MockRouter) -> None:
        # Given: a success response that is not JSON
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, text="<html>proxy</html>"))

        # When / Then: the error is a contract error
        with pytest.raises(InvalidResponseError, match="json_invalid"):
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)


class TestErrorMapping:
    @pytest.mark.parametrize(("make_response", "error", "match"), START_RUN_ERROR_CASES)
    def test_start_run_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: an API failure
        response = make_response()
        respx_mock.post(RUNS_URL).mock(return_value=response)

        # When / Then: the SDK raises the matching error type with a specific message
        with pytest.raises(error, match=match) as raised:
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        assert isinstance(raised.value, SplunkAOAPIError)
        assert raised.value.status_code == response.status_code

    @pytest.mark.parametrize(("status_code", "body"), SENSITIVE_ERROR_BODIES)
    def test_error_text_holds_no_field_of_the_body(
        self, respx_mock: MockRouter, status_code: int, body: dict[str, Any]
    ) -> None:
        # Given: an error body whose fields echo private content
        response = httpx.Response(status_code, json=body)
        respx_mock.post(MESSAGES_URL).mock(return_value=response)

        # When: a message is generated
        with pytest.raises(SplunkAOAPIError) as raised:
            simulations.generate_message(SESSION, messages=[])

        # Then: the error text holds SDK text only, and the error keeps the original bytes
        assert "SECRET" not in str(raised.value)
        assert raised.value.content == response.content

    def test_project_lookup_error_text_holds_no_field_of_the_body(self, respx_mock: MockRouter) -> None:
        # Given: a project lookup that fails with private content in the body
        response = httpx.Response(403, json={"detail": "SECRET DETAIL", "echo": "SECRET PROMPT"})
        respx_mock.get(PROJECTS_URL).mock(return_value=response)

        # When / Then: the error names the missing permission, holds no field of the body, and keeps the bytes
        with pytest.raises(ForbiddenError, match=r"permission to read projects\. \(HTTP 403\)$") as raised:
            simulations.start_run(project_name="my-project", scenario_id=SCENARIO_ID)
        assert "SECRET" not in str(raised.value)
        assert raised.value.content == response.content

    def test_unknown_project_name_raises_not_found(self, respx_mock: MockRouter) -> None:
        # Given: a project lookup that finds no project
        respx_mock.get(PROJECTS_URL).mock(return_value=httpx.Response(200, json=[]))

        # When / Then: the run fails with the SDK's project-not-found error
        with pytest.raises(NotFoundError, match='Project "my-project" not found'):
            simulations.start_run(project_name="my-project", scenario_id=SCENARIO_ID)

    def test_project_lookup_contract_violation(self, respx_mock: MockRouter) -> None:
        # Given: a project lookup response with an ID that is not a UUID
        respx_mock.get(PROJECTS_URL).mock(return_value=httpx.Response(200, json=[{"id": "SECRET"}]))

        # When / Then: the lookup raises a contract error that names the location only
        with pytest.raises(InvalidResponseError, match=r"/projects \(0\.id: uuid_parsing\)") as raised:
            simulations.start_run(project_name="my-project", scenario_id=SCENARIO_ID)
        assert "SECRET" not in str(raised.value)

    def test_forbidden_scenario_query_names_read_permission(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: credentials without read access to scenarios
        respx_mock.post(QUERY_URL).mock(return_value=_error(403))

        # When / Then: the error names the missing permission
        with pytest.raises(ForbiddenError, match="read scenarios"):
            simulations.start_run(project_name="my-project", scenario_name="Refund request")


class TestSessions:
    def test_start_session_returns_session_with_run_ids(self, respx_mock: MockRouter) -> None:
        # Given: a running simulation run
        respx_mock.post(SESSIONS_URL).mock(
            return_value=httpx.Response(200, json={"simulation_session_id": str(SESSION_ID)})
        )

        # When: a session starts
        session = simulations.start_session(RUN)

        # Then: the session carries the run's IDs
        assert session == SESSION

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_session_context_tags_sdk_and_processor_spans(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: two in-memory exporters for the SDK logger and Splunk AO processor
        sdk_exporter = InMemorySpanExporter()
        sdk_factory = MagicMock(return_value=sdk_exporter)
        build_exporter = partial(logger_module.build_o11y_exporter, _exporter_factory=sdk_factory)
        monkeypatch.setattr(logger_module, "build_o11y_exporter", build_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)
        processor_exporter = InMemorySpanExporter()
        processor_factory = MagicMock(return_value=processor_exporter)
        provider = TracerProvider()
        provider.add_span_processor(
            SplunkAOSpanProcessor(
                project="Native project",
                experiment_id="native-experiment",
                _exporter_factory=processor_factory,
                SpanProcessor=SimpleSpanProcessor,
            )
        )
        tracer = provider.get_tracer(__name__)

        @log(span_type="workflow")
        def answer() -> str:
            with tracer.start_as_current_span("lookup"):
                return "answer"

        # When: an agent produces both kinds of spans inside and outside the session context
        try:
            with simulations.session_context(SESSION):
                assert answer() == "answer"
                with simulations.session_context(SESSION):
                    pass
            with splunk_ao_context(project=SESSION.project_name, agent_stream=SESSION.agent_stream_name):
                assert answer() == "answer"
        finally:
            provider.shutdown()

        # Then: the local logger selects the scenario and the processor keeps its configured experiment
        simulation_call, ordinary_call = sdk_factory.call_args_list
        simulated_sdk, ordinary_sdk = sdk_exporter.get_finished_spans()
        assert (
            simulated_sdk.resource.attributes["splunk_ao.project.id"]
            == simulation_call.kwargs["headers"]["projectid"]
            == str(PROJECT_ID)
        )
        assert (
            simulated_sdk.resource.attributes["splunk_ao.logstream.id"]
            == simulation_call.kwargs["headers"]["logstreamid"]
            == str(AGENT_STREAM_ID)
        )
        assert (
            ordinary_sdk.resource.attributes["splunk_ao.project.name"]
            == ordinary_call.kwargs["headers"]["project"]
            == SESSION.project_name
        )
        assert (
            ordinary_sdk.resource.attributes["splunk_ao.logstream.name"]
            == ordinary_call.kwargs["headers"]["logstream"]
            == SESSION.agent_stream_name
        )
        native_headers = processor_factory.call_args.kwargs["headers"]
        for span in processor_exporter.get_finished_spans():
            assert span.resource.attributes["splunk_ao.project.name"] == native_headers["project"] == "Native project"
            assert (
                span.resource.attributes["splunk_ao.experiment.id"]
                == native_headers["experimentid"]
                == ("native-experiment")
            )
            assert "splunk_ao.project.id" not in span.resource.attributes
            assert "splunk_ao.logstream.id" not in span.resource.attributes

        # Both paths tag only the simulation spans
        for exporter in (sdk_exporter, processor_exporter):
            simulated, ordinary = exporter.get_finished_spans()
            assert simulated.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
            assert simulated.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
            assert simulated.attributes["splunk_ao.simulation.scenario_id"] == str(SCENARIO_ID)
            assert "gen_ai.conversation.id" not in ordinary.attributes
            assert "splunk_ao.simulation.run_id" not in ordinary.attributes
            assert "splunk_ao.simulation.scenario_id" not in ordinary.attributes

    @pytest.mark.parametrize("deployment", ("standalone", "o11y"))
    @pytest.mark.parametrize("rename", (False, True), ids=("duplicate-names", "renamed-destination"))
    def test_session_context_uses_destination_ids(
        self, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, deployment: str, rename: bool
    ) -> None:
        # Given: a renamed destination or a second destination with the same display names
        destination = (
            {"project_name": "Renamed project", "agent_stream_name": "Renamed stream"}
            if rename
            else {"project_id": uuid4(), "agent_stream_id": uuid4()}
        )
        second = SESSION.model_copy(update={"simulation_session_id": uuid4(), **destination})
        first_exporter = InMemorySpanExporter()
        second_exporter = InMemorySpanExporter()
        exporter_factory = MagicMock(side_effect=[first_exporter, second_exporter])
        if deployment == "o11y":
            request.getfixturevalue("o11y_telemetry")
        build_name = f"build_{deployment}_exporter"
        build_exporter = getattr(logger_module, build_name)
        monkeypatch.setattr(logger_module, build_name, partial(build_exporter, _exporter_factory=exporter_factory))
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)

        @log(span_type="workflow")
        def answer() -> None:
            pass

        # When: both sessions run
        for session in (SESSION, second):
            with simulations.session_context(session):
                assert splunk_ao_context.get_current_project() == session.project_name
                assert splunk_ao_context.get_current_agent_stream() == session.agent_stream_name
                answer()

        # Then: exporter reuse follows the destination IDs
        assert exporter_factory.call_count == (1 if rename else 2)
        second_destination = first_exporter if rename else second_exporter
        first_span = first_exporter.get_finished_spans()[0]
        second_span = second_destination.get_finished_spans()[-1]
        for span, session in ((first_span, SESSION), (second_span, second)):
            assert span.attributes["gen_ai.conversation.id"] == str(session.simulation_session_id)
            assert span.resource.attributes["splunk_ao.project.id"] == str(session.project_id)
            assert span.resource.attributes["splunk_ao.logstream.id"] == str(session.agent_stream_id)
        for call, session in zip(
            exporter_factory.call_args_list, (SESSION,) if rename else (SESSION, second), strict=True
        ):
            assert call.kwargs["headers"]["projectid"] == str(session.project_id)
            assert call.kwargs["headers"]["logstreamid"] == str(session.agent_stream_id)

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_cloud_simulation_spans_keep_an_explicit_logger_destination(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: an agent that exports its spans in memory
        exporter = InMemorySpanExporter()
        exporter_factory = MagicMock(return_value=exporter)
        build_exporter = partial(logger_module.build_o11y_exporter, _exporter_factory=exporter_factory)
        monkeypatch.setattr(logger_module, "build_o11y_exporter", build_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)

        @log(span_type="workflow")
        def answer() -> None:
            pass

        # When: callers request their own routing inside a simulation
        with simulations.session_context(SESSION):
            default = splunk_ao_context.get_logger_instance()
            explicit = splunk_ao_context.get_logger_instance(project="Explicit", agent_stream="explicit-stream")
            with splunk_ao_context(project="Scoped", agent_stream="scoped-stream"):
                scoped = splunk_ao_context.get_logger_instance()
                answer()
            restored = splunk_ao_context.get_logger_instance()

        # Then: the scoped destination agrees with the request headers and the span retains its simulation tags
        assert (default.project_id, default.agent_stream_id) == (str(SESSION.project_id), str(SESSION.agent_stream_id))
        assert (explicit.project_name, explicit.agent_stream_name) == ("Explicit", "explicit-stream")
        (span,) = exporter.get_finished_spans()
        assert (scoped.project_name, scoped.agent_stream_name) == ("Scoped", "scoped-stream")
        headers = exporter_factory.call_args.kwargs["headers"]
        assert span.resource.attributes["splunk_ao.project.name"] == headers["project"] == "Scoped"
        assert span.resource.attributes["splunk_ao.logstream.name"] == headers["logstream"] == "scoped-stream"
        assert "splunk_ao.project.id" not in span.resource.attributes
        assert "splunk_ao.logstream.id" not in span.resource.attributes
        assert span.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
        assert span.attributes["splunk_ao.simulation.scenario_id"] == str(SCENARIO_ID)
        assert restored is default

    def test_standalone_simulation_spans_override_an_explicit_experiment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: the real standalone normalization path with an in-memory transport
        exporter = InMemorySpanExporter()
        factory = MagicMock(return_value=exporter)
        build_exporter = partial(logger_module.build_standalone_exporter, _exporter_factory=factory)
        monkeypatch.setattr(logger_module, "build_standalone_exporter", build_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)
        warn = MagicMock()
        monkeypatch.setattr(simulation_context._logger, "warning", warn)
        experiment_id = str(uuid4())

        @log(span_type="workflow")
        def answer() -> None:
            pass

        # When: the same configured experiment logger runs with and without simulation routing
        explicit_session_id = "explicit-conversation"
        with simulations.session_context(SESSION):
            with splunk_ao_context(project_id=str(OTHER_PROJECT_ID), experiment_id=experiment_id):
                answer()
                with splunk_ao_context(
                    project_id=str(OTHER_PROJECT_ID), experiment_id=experiment_id, include_in_simulation=False
                ):
                    answer()
                answer()
            with splunk_ao_context(
                project_id=str(OTHER_PROJECT_ID), experiment_id=experiment_id, session_id=explicit_session_id
            ):
                answer()
        with splunk_ao_context(project_id=str(OTHER_PROJECT_ID), experiment_id=experiment_id):
            answer()

        # Then: the request headers keep the fallback while the simulation Resource selects the scenario
        assert factory.call_count == 1
        headers = factory.call_args.kwargs["headers"]
        assert headers["projectid"] == str(OTHER_PROJECT_ID)
        assert headers["experimentid"] == experiment_id
        assert "logstreamid" not in headers
        first, excluded, restored, explicit, ordinary = exporter.get_finished_spans()
        for span, conversation in (
            (first, str(SESSION_ID)),
            (restored, str(SESSION_ID)),
            (explicit, explicit_session_id),
        ):
            assert span.resource.attributes["splunk_ao.project.id"] == str(PROJECT_ID)
            assert span.resource.attributes["splunk_ao.logstream.id"] == str(AGENT_STREAM_ID)
            assert "splunk_ao.experiment.id" not in span.resource.attributes
            assert span.attributes["gen_ai.conversation.id"] == conversation
            assert span.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
            assert span.attributes["splunk_ao.simulation.scenario_id"] == str(SCENARIO_ID)
        for span in (excluded, ordinary):
            assert span.resource.attributes["splunk_ao.project.id"] == str(OTHER_PROJECT_ID)
            assert span.resource.attributes["splunk_ao.experiment.id"] == experiment_id
            assert "splunk_ao.logstream.id" not in span.resource.attributes
            assert "splunk_ao.simulation.run_id" not in span.attributes
            assert "splunk_ao.simulation.scenario_id" not in span.attributes
        assert "gen_ai.conversation.id" not in excluded.attributes
        warn.assert_called_once_with("The simulation route overrides the configured experiment destination.")

    @pytest.mark.parametrize("flush_logger_manually", (False, True))
    def test_exit_flushes_the_explicit_logger_and_native_simulation_spans(
        self, monkeypatch: pytest.MonkeyPatch, flush_logger_manually: bool
    ) -> None:
        # Given: two processors whose background timers will not fire during the session
        monkeypatch.setenv("OTEL_BSP_SCHEDULE_DELAY", "60000")
        sdk_exporter = InMemorySpanExporter()
        sdk_sink = build_span_sink(sdk_exporter)
        flush_sdk = MagicMock(wraps=sdk_sink.force_flush)
        monkeypatch.setattr(sdk_sink, "force_flush", flush_sdk)
        logger = logger_module.SplunkAOLogger(
            project_id=str(OTHER_PROJECT_ID), agent_stream_id=str(uuid4()), _sink=sdk_sink
        )
        native_exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SplunkAOSpanProcessor(_exporter=native_exporter))

        # When: the agent logs through both preconfigured paths
        try:
            with simulations.session_context(SESSION):
                logger.start_trace()
                logger.add_workflow_span(input="request", name="explicit SDK span")
                logger.conclude(conclude_all=True)
                provider.get_tracer(__name__).start_span("native span").end()
                assert not sdk_exporter.get_finished_spans()
                assert not native_exporter.get_finished_spans()
                if flush_logger_manually:
                    logger.flush()

            # Then: both completed spans have been flushed for this simulation
            for exporter in (sdk_exporter, native_exporter):
                (span,) = exporter.get_finished_spans()
                assert span.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
            flush_sdk.assert_called_once()
        finally:
            provider.shutdown()
            logger.terminate()

    def test_native_span_uses_its_explicit_parent_simulation_and_conversation(self) -> None:
        # Given: a native span in a simulation and another simulation in the active execution context
        exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SplunkAOSpanProcessor(_exporter=exporter, SpanProcessor=SimpleSpanProcessor))
        tracer = provider.get_tracer(__name__)
        other = SESSION.model_copy(update={"simulation_session_id": uuid4(), "simulation_run_id": uuid4()})
        try:
            # When: the new span names the first simulation's span as its explicit parent
            with simulations.session_context(SESSION), tracer.start_as_current_span("parent") as parent:
                parent_context = otel_context.get_current()
                with simulations.session_context(other):
                    tracer.start_span("child", context=parent_context).end()

            # Then: the child's run and conversation match its parent
            child, _ = exporter.get_finished_spans()
            assert child.parent == parent.get_span_context()
            assert child.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
            assert child.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
        finally:
            provider.shutdown()

    @pytest.mark.asyncio
    async def test_exit_flushes_spans_after_cancelled_async_flush(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: an explicit logger whose background timer will not fire during the session
        monkeypatch.setenv("OTEL_BSP_SCHEDULE_DELAY", "60000")
        exporter = InMemorySpanExporter()
        sink = build_span_sink(exporter)
        logger = logger_module.SplunkAOLogger(
            project_id=str(OTHER_PROJECT_ID), agent_stream_id=str(uuid4()), _sink=sink
        )

        try:
            with simulations.session_context(SESSION):
                logger.start_trace()
                logger.add_workflow_span(input="request", name="span before cancelled flush")
                logger.conclude(conclude_all=True)

                # When: the async flush is cancelled before the worker can drain the sink
                cancelled_worker = AsyncMock(side_effect=asyncio.CancelledError)
                with monkeypatch.context() as mocks:
                    mocks.setattr(asyncio, "to_thread", cancelled_worker)
                    with pytest.raises(asyncio.CancelledError):
                        await logger.async_flush()
                cancelled_worker.assert_awaited_once_with(sink.force_flush)
                assert not exporter.get_finished_spans()

            # Then: exiting the session drains the queued simulation span
            (span,) = exporter.get_finished_spans()
            assert span.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
        finally:
            logger.terminate()

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_splunk_ao_context_selects_and_restores_routing_ids(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(logger_module, "build_o11y_exporter", lambda *_: InMemorySpanExporter())
        with splunk_ao_context(project_id=str(PROJECT_ID), agent_stream_id=str(AGENT_STREAM_ID)):
            outer = splunk_ao_context.get_logger_instance()
            assert (outer.project_id, outer.agent_stream_id) == (str(PROJECT_ID), str(AGENT_STREAM_ID))
            with pytest.raises(ValueError, match="both project name and ID"):
                splunk_ao_context(project="invalid", project_id=str(OTHER_PROJECT_ID))
            with pytest.raises(ValueError, match="both agent stream name and ID"):
                splunk_ao_context(agent_stream="invalid", agent_stream_id=str(AGENT_STREAM_ID))
            with splunk_ao_context(project="Inner", agent_stream="inner-stream"):
                inner = splunk_ao_context.get_logger_instance()
                assert (inner.project_name, inner.agent_stream_name) == ("Inner", "inner-stream")
            assert splunk_ao_context.get_logger_instance() is outer

    def test_session_context_resolves_agent_control_target_without_a_logger(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: no environment override for the Agent Control target
        monkeypatch.delenv("SPLUNK_AO_AGENT_STREAM_ID", raising=False)
        monkeypatch.delenv("SPLUNK_AO_LOG_STREAM_ID", raising=False)

        # When: Agent Control resolves the destination within the session
        with simulations.session_context(SESSION):
            default = get_agent_control_target()
            override = get_agent_control_target(agent_stream_id=str(OTHER_PROJECT_ID))

        # Then: the session IDs are available before logger creation and explicit IDs still take precedence
        assert (default.project_id, default.target_id) == (str(SESSION.project_id), str(SESSION.agent_stream_id))
        assert override.target_id == str(OTHER_PROJECT_ID)

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_nested_simulation_sessions_keep_sdk_traces_separate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: two sessions for the same run and agent stream
        nested = SESSION.model_copy(update={"simulation_session_id": uuid4()})
        exporter = InMemorySpanExporter()
        build_exporter = MagicMock(return_value=exporter)
        monkeypatch.setattr(logger_module, "build_o11y_exporter", build_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)

        @log(span_type="workflow")
        def nested_agent() -> None:
            pass

        @log(span_type="workflow")
        def outer_child() -> None:
            pass

        @log(span_type="workflow")
        def outer_agent() -> None:
            with simulations.session_context(SESSION):
                outer_child()
            with simulations.session_context(nested):
                nested_agent()
            outer_child()

        # When: an agent starts work for a second session before it finishes the first
        with simulations.session_context(SESSION):
            outer_agent()

        # Then: the sessions have independent trace roots and share the configured destination
        routing = build_exporter.call_args.args[1]
        assert routing.project_id == str(SESSION.project_id)
        assert routing.agent_stream_id == str(SESSION.agent_stream_id)
        assert build_exporter.call_count == 1
        first_child, inner, last_child, outer = exporter.get_finished_spans()
        assert inner.attributes["gen_ai.conversation.id"] == str(nested.simulation_session_id)
        assert outer.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
        assert inner.context.trace_id != outer.context.trace_id
        assert inner.parent is None
        for child in (first_child, last_child):
            assert child.parent == outer.context
            assert child.attributes["gen_ai.conversation.id"] == str(SESSION_ID)

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_nested_simulation_sessions_keep_native_traces_separate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: two sessions and a native tracer configured independently of the SDK logger
        for key in ("SPLUNK_AO_REALM", "SPLUNK_AO_O11Y_TOKEN", "SPLUNK_AO_O11Y_API_TOKEN", "SPLUNK_AO_O11Y_API_URL"):
            monkeypatch.delenv(key, raising=False)
        nested = SESSION.model_copy(update={"simulation_session_id": uuid4()})
        exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SplunkAOSpanProcessor(_exporter=exporter, SpanProcessor=SimpleSpanProcessor))
        tracer = provider.get_tracer(__name__)

        # When: a second session starts a span while the outer span is active
        token = otel_context.attach(baggage.set_baggage("request-key", "example"))
        try:
            with tracer.start_as_current_span("caller"):
                with simulations.session_context(SESSION), tracer.start_as_current_span("outer"):
                    with simulations.session_context(SESSION), tracer.start_as_current_span("same_session"):
                        pass
                    with simulations.session_context(nested), tracer.start_as_current_span("inner"):
                        assert baggage.get_baggage("request-key") == "example"
                    with tracer.start_as_current_span("continued"):
                        pass
        finally:
            otel_context.detach(token)
            provider.shutdown()

        # Then: only the span for the different session starts a new trace
        spans = {span.name: span for span in exporter.get_finished_spans()}
        outer, inner = spans["outer"], spans["inner"]
        assert inner.attributes["gen_ai.conversation.id"] == str(nested.simulation_session_id)
        assert outer.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
        assert inner.context.trace_id != outer.context.trace_id
        assert inner.parent is None
        assert outer.parent == spans["caller"].context
        assert spans["same_session"].parent == outer.context
        assert spans["continued"].parent == outer.context
        assert spans["continued"].attributes["gen_ai.conversation.id"] == str(SESSION_ID)

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_session_context_isolates_spans_from_an_active_sdk_trace(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: an ordinary agent and a simulation session that share a logger destination
        monkeypatch.delenv("SPLUNK_AO_PROJECT")
        monkeypatch.delenv("SPLUNK_AO_AGENT_STREAM", raising=False)
        monkeypatch.delenv("SPLUNK_AO_LOG_STREAM")
        monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", str(PROJECT_ID))
        monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM_ID", str(AGENT_STREAM_ID))
        sdk_exporter = InMemorySpanExporter()
        monkeypatch.setattr(logger_module, "build_o11y_exporter", lambda *_: sdk_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)
        native_exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(SplunkAOSpanProcessor(_exporter=native_exporter, SpanProcessor=SimpleSpanProcessor))
        tracer = provider.get_tracer(__name__)
        ordinary_logger = splunk_ao_context.get_logger_instance()

        @log(span_type="workflow")
        def simulated_agent() -> None:
            with tracer.start_as_current_span("simulation child"):
                pass

        @log(span_type="workflow")
        def caller() -> None:
            with simulations.session_context(SESSION):
                assert splunk_ao_context.get_logger_instance() is ordinary_logger
                with tracer.start_as_current_span("simulation root"):
                    pass
                simulated_agent()
            with tracer.start_as_current_span("caller continued"):
                pass

        # When: the ordinary SDK trace starts a simulation, then continues its own work
        try:
            caller()
            ordinary_logger.flush()
        finally:
            provider.shutdown()

        # Then: simulation spans start separate roots, and leaving restores the caller's parent
        simulated, ordinary = sdk_exporter.get_finished_spans()
        native_spans = {span.name: span for span in native_exporter.get_finished_spans()}
        native_root = native_spans["simulation root"]
        assert simulated.parent is None
        assert simulated.context.trace_id != ordinary.context.trace_id
        assert native_root.parent is None
        assert native_root.context.trace_id != ordinary.context.trace_id
        assert native_spans["simulation child"].parent == simulated.context
        assert native_spans["caller continued"].parent == ordinary.context
        assert simulated.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
        assert native_root.attributes["gen_ai.conversation.id"] == str(SESSION_ID)

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_session_context_uses_enclosing_logger_mode(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: a logger context whose mode differs from the environment
        monkeypatch.setattr(logger_module, "build_o11y_exporter", lambda *_: InMemorySpanExporter())
        monkeypatch.setenv("SPLUNK_AO_MODE", "batch")

        # When / Then: the simulation uses the surrounding logger mode
        with splunk_ao_context(mode="distributed"):
            with simulations.session_context(SESSION):
                assert splunk_ao_context.get_logger_instance().mode == "distributed"

    @pytest.mark.asyncio
    @pytest.mark.usefixtures("o11y_telemetry")
    async def test_simulation_context_isolates_concurrent_sessions(self) -> None:
        # Given: two overlapping tasks created from the same active context
        nested = SESSION.model_copy(
            update={"simulation_session_id": OTHER_SCENARIO_ID, "agent_stream_name": "nested-stream"}
        )
        second = SESSION.model_copy(
            update={
                "simulation_session_id": OTHER_PROJECT_ID,
                "project_name": "Other",
                "agent_stream_name": "other-stream",
            }
        )
        first_entered, second_entered, first_exited = asyncio.Event(), asyncio.Event(), asyncio.Event()

        async def first_task() -> None:
            try:
                with simulations.session_context(SESSION):
                    with simulations.session_context(nested):
                        first_entered.set()
                        await second_entered.wait()
                        assert get_effective_session_id() == str(nested.simulation_session_id)
                    assert splunk_ao_context.get_current_project() == SESSION.project_name
                    assert splunk_ao_context.get_current_agent_stream() == SESSION.agent_stream_name
                    assert get_effective_session_id() == str(SESSION_ID)
            finally:
                first_exited.set()
            assert splunk_ao_context.get_current_project() == "Outer"
            assert get_effective_session_id() == "outer-session"

        async def second_task() -> None:
            await first_entered.wait()
            with simulations.session_context(second):
                second_entered.set()
                await first_exited.wait()
                assert splunk_ao_context.get_current_agent_stream() == second.agent_stream_name
                assert get_effective_session_id() == str(second.simulation_session_id)
            assert splunk_ao_context.get_current_project() == "Outer"
            assert get_effective_session_id() == "outer-session"

        # When: the first task exits before the second
        with splunk_ao_context(project="Outer", agent_stream="outer-stream", session_id="outer-session"):
            await asyncio.gather(first_task(), second_task())
            # Then: each task restores its own inherited session
            assert get_effective_session_id() == "outer-session"

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_simulation_context_restores_session_after_exception(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: API access without telemetry credentials and no cached logger
        monkeypatch.delenv("SPLUNK_AO_O11Y_TOKEN")
        monkeypatch.setenv("SPLUNK_AO_O11Y_API_TOKEN", "test-api-token")
        outer_selection = get_session_selection()

        # When: the agent raises inside the scope
        with pytest.raises(RuntimeError, match="agent failed"), simulations.session_context(SESSION):
            raise RuntimeError("agent failed")

        # Then: the caller's selection is restored
        assert get_session_selection() == outer_selection

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_session_context_flushes_on_exit_for_each_session(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: two simulation sessions that share a logger
        nested = SESSION.model_copy(update={"simulation_session_id": uuid4()})
        flush = MagicMock()
        monkeypatch.setattr(logger_module.SplunkAOLogger, "flush", flush)

        # When: a session re-enters itself and then enters a different session
        with simulations.session_context(SESSION):
            splunk_ao_context.get_logger_instance()
            with simulations.session_context(SESSION):
                pass
            flush.assert_not_called()
            with simulations.session_context(nested):
                pass
            flush.assert_called_once()

        # Then: each distinct session flushes once when it exits
        assert flush.call_count == 2

    @pytest.mark.usefixtures("o11y_telemetry")
    def test_simulation_context_restores_scope_when_flush_fails(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: an agent failure followed by a failure in the cached logger's flush
        flush = MagicMock(side_effect=RuntimeError("export failed"))
        with splunk_ao_context(project="Outer", agent_stream="outer-stream", session_id="outer-session"):
            with monkeypatch.context() as mocks:
                mocks.setattr(logger_module.SplunkAOLogger, "flush", flush)

                # When: the agent raises inside the simulation
                with pytest.raises(ValueError, match="agent failed"), simulations.session_context(SESSION):
                    splunk_ao_context.get_logger_instance()
                    raise ValueError("agent failed")

            # Then: the caller receives the agent failure and its original context
            flush.assert_called_once()
            assert splunk_ao_context.get_current_project() == "Outer"
            assert splunk_ao_context.get_current_agent_stream() == "outer-stream"
            assert get_effective_session_id() == "outer-session"

    @pytest.mark.parametrize(("make_response", "error", "match"), START_SESSION_ERROR_CASES)
    def test_start_session_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a run that cannot start a session
        respx_mock.post(SESSIONS_URL).mock(return_value=make_response())

        # When / Then: the error is specific
        with pytest.raises(error, match=match):
            simulations.start_session(RUN)

    def test_start_session_rejects_wrong_type(self, respx_mock: MockRouter) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: a session object in place of a run fails locally, without a request
        with pytest.raises(ValueError, match="run must be a SimulationRun"):
            simulations.start_session(SESSION)  # type: ignore[arg-type]
        assert len(respx_mock.calls) == sent_before

    def test_start_session_uses_o11y_prefix_and_token(
        self, respx_mock: MockRouter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: an O11y Cloud API client
        client = O11yApiClient(
            host="https://api.lab0.observability.splunkcloud.com", o11y_token=SecretStr("tok"), jwt_token=SecretStr("")
        )
        monkeypatch.setattr(simulations, "_api_client", lambda: client)
        route = respx_mock.post(
            f"https://api.lab0.observability.splunkcloud.com/ao/api/projects/{PROJECT_ID}/scenarios/{SCENARIO_ID}"
            f"/runs/{RUN_ID}/sessions"
        ).mock(return_value=httpx.Response(200, json={"simulation_session_id": str(SESSION_ID)}))

        # When: a session starts
        simulations.start_session(RUN)

        # Then: the request uses the O11y path prefix and token header
        assert route.calls.last.request.headers["X-SF-Token"] == "tok"


class TestGenerateMessage:
    def test_first_message_sends_empty_conversation(self, respx_mock: MockRouter) -> None:
        # Given: a new session
        route = respx_mock.post(MESSAGES_URL).mock(
            return_value=httpx.Response(200, json=_message_body("I want a refund."))
        )

        # When: the first actor message is generated
        generated = simulations.generate_message(SESSION, messages=[])

        # Then: the request has no messages, and the reply is an SDK message
        assert _sent_json(route) == {"messages": []}
        assert generated == GeneratedMessage(
            message=Message(role="user", content="I want a refund."), conversation_ended=False
        )
        assert isinstance(generated.message, Message)

    def test_conversation_round_trips_exactly(self, respx_mock: MockRouter) -> None:
        # Given: a conversation with text parts and a tool call
        route = respx_mock.post(MESSAGES_URL).mock(
            return_value=httpx.Response(200, json=_message_body("Thanks.", conversation_ended=True))
        )
        messages = [
            Message(role="user", content=[{"type": "text", "text": "Refund order 7."}]),
            Message(role="assistant", content="", tool_calls=[TOOL_CALL]),
            Message(role="tool", content="shipped", tool_call_id="call-1"),
            LoggedMessage(role="assistant", content="Your refund is on its way."),
        ]

        # When: the next message is generated
        generated = simulations.generate_message(SESSION, messages=messages)

        # Then: the request holds the API's message shape for each message
        assert _sent_json(route) == {
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "Refund order 7."}],
                    "tool_call_id": None,
                    "tool_calls": None,
                },
                {"role": "assistant", "content": "", "tool_call_id": None, "tool_calls": [TOOL_CALL]},
                {"role": "tool", "content": "shipped", "tool_call_id": "call-1", "tool_calls": None},
                {
                    "role": "assistant",
                    "content": "Your refund is on its way.",
                    "tool_call_id": None,
                    "tool_calls": None,
                },
            ]
        }
        assert generated.conversation_ended is True

    def test_new_session_is_retried_until_visible(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API finds on the third request
        route = respx_mock.post(MESSAGES_URL).mock(
            side_effect=[
                _error(404, simulations._SESSION_NOT_FOUND),
                _error(404, simulations._SESSION_NOT_FOUND),
                httpx.Response(200, json=_message_body()),
            ]
        )

        # When: a message is generated
        generated = simulations.generate_message(SESSION, messages=[])

        # Then: the SDK retried, and the message is returned
        assert route.call_count == 3
        assert generated.message.content == "Hi"

    def test_missing_session_raises_after_retries(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API never finds
        route = respx_mock.post(MESSAGES_URL).mock(return_value=_error(404, simulations._SESSION_NOT_FOUND))

        # When / Then: the SDK retries once per delay, then raises
        with pytest.raises(NotFoundError, match=f"Simulation session {SESSION_ID} was not found"):
            simulations.generate_message(SESSION, messages=[])
        assert route.call_count == 1 + len(simulations.SESSION_LOOKUP_RETRY_DELAYS_SECONDS)

    def test_empty_retry_delays_disable_retries(self, respx_mock: MockRouter, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: no retry delays
        monkeypatch.setattr(simulations, "SESSION_LOOKUP_RETRY_DELAYS_SECONDS", ())
        route = respx_mock.post(MESSAGES_URL).mock(return_value=_error(404, simulations._SESSION_NOT_FOUND))

        # When / Then: the first failure raises
        with pytest.raises(NotFoundError, match="Simulation session"):
            simulations.generate_message(SESSION, messages=[])
        assert route.call_count == 1

    def test_other_not_found_errors_are_not_retried(self, respx_mock: MockRouter) -> None:
        # Given: a run that does not exist
        route = respx_mock.post(MESSAGES_URL).mock(return_value=_error(404, simulations._RUN_NOT_FOUND))

        # When / Then: the SDK raises at once
        with pytest.raises(NotFoundError, match="Simulation run"):
            simulations.generate_message(SESSION, messages=[])
        assert route.call_count == 1

    @pytest.mark.parametrize(("make_response", "error", "match"), GENERATE_MESSAGE_ERROR_CASES)
    def test_generate_message_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a session whose next message fails
        respx_mock.post(MESSAGES_URL).mock(return_value=make_response())

        # When / Then: the error is specific
        with pytest.raises(error, match=match):
            simulations.generate_message(SESSION, messages=[])

    @pytest.mark.parametrize(("body", "match"), MESSAGE_CONTRACT_VIOLATIONS)
    def test_message_contract_violations(self, respx_mock: MockRouter, body: dict[str, Any], match: str) -> None:
        # Given: a success response that breaks the message contract
        respx_mock.post(MESSAGES_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match=match):
            simulations.generate_message(SESSION, messages=[])

    def test_empty_message_at_end_is_accepted(self, respx_mock: MockRouter) -> None:
        # Given: an empty actor message that ends the conversation
        respx_mock.post(MESSAGES_URL).mock(
            return_value=httpx.Response(200, json=_message_body("", conversation_ended=True))
        )

        # When: a message is generated
        generated = simulations.generate_message(SESSION, messages=[])

        # Then: the end of the conversation is returned
        assert generated.conversation_ended is True

    @pytest.mark.parametrize(("messages", "match"), INVALID_MESSAGES)
    def test_invalid_messages_fail_before_any_request(self, respx_mock: MockRouter, messages: Any, match: str) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid messages raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            simulations.generate_message(SESSION, messages=messages)
        assert len(respx_mock.calls) == sent_before


class TestSimulateToolCall:
    @pytest.mark.parametrize(("body", "expected"), TOOL_RESULT_CASES)
    def test_each_result_type_is_returned(self, respx_mock: MockRouter, body: dict[str, Any], expected: object) -> None:
        # Given: a simulated tool result
        route = respx_mock.post(TOOL_CALLS_URL).mock(return_value=httpx.Response(200, json=body))

        # When: a tool call is simulated
        result = simulations.simulate_tool_call(SESSION, tool_name="  lookup_order ", arguments={"id": 7})

        # Then: the request holds the stripped name, and the result has the matching public type
        assert _sent_json(route) == {"tool_name": "lookup_order", "arguments": {"id": 7}}
        assert result == expected
        assert type(result) is type(expected)

    def test_result_extra_fields_are_ignored_but_public_models_forbid_them(self, respx_mock: MockRouter) -> None:
        # Given: a tool result with a field that a newer API adds
        respx_mock.post(TOOL_CALLS_URL).mock(
            return_value=httpx.Response(200, json={"return_type": "string", "return_value": "ok", "added": 1})
        )

        # When: a tool call is simulated
        result = simulations.simulate_tool_call(SESSION, tool_name="ping")

        # Then: the result is the public model, which rejects extra fields
        assert type(result) is StringToolResult
        assert result == StringToolResult(return_type="string", return_value="ok")
        with pytest.raises(ValidationError):
            StringToolResult(return_type="string", return_value="ok", added=1)  # type: ignore[call-arg]

    def test_arguments_default_to_empty_object(self, respx_mock: MockRouter) -> None:
        # Given: a tool without arguments
        route = respx_mock.post(TOOL_CALLS_URL).mock(
            return_value=httpx.Response(200, json={"return_type": "boolean", "return_value": True})
        )

        # When: a tool call is simulated without arguments
        simulations.simulate_tool_call(SESSION, tool_name="ping")

        # Then: the request sends an empty object
        assert _sent_json(route) == {"tool_name": "ping", "arguments": {}}

    def test_new_session_is_retried(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API finds on the second request
        route = respx_mock.post(TOOL_CALLS_URL).mock(
            side_effect=[
                _error(404, simulations._SESSION_NOT_FOUND),
                httpx.Response(200, json={"return_type": "string", "return_value": "ok"}),
            ]
        )

        # When: a tool call is simulated
        result = simulations.simulate_tool_call(SESSION, tool_name="ping")

        # Then: the SDK retried once
        assert route.call_count == 2
        assert isinstance(result, StringToolResult)

    @pytest.mark.parametrize("body", TOOL_RESULT_CONTRACT_VIOLATIONS)
    def test_result_contract_violations(self, respx_mock: MockRouter, body: dict[str, Any]) -> None:
        # Given: a tool result that breaks the contract
        respx_mock.post(TOOL_CALLS_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match="tool_calls"):
            simulations.simulate_tool_call(SESSION, tool_name="ping")

    @pytest.mark.parametrize(("kwargs", "match"), INVALID_TOOL_CALL_ARGUMENTS)
    def test_invalid_inputs_fail_before_any_request(
        self, respx_mock: MockRouter, kwargs: dict[str, Any], match: str
    ) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid inputs raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            simulations.simulate_tool_call(SESSION, **kwargs)
        assert len(respx_mock.calls) == sent_before

    def test_ended_session_raises_conflict(self, respx_mock: MockRouter) -> None:
        # Given: a session that has ended
        respx_mock.post(TOOL_CALLS_URL).mock(return_value=_error(409, simulations._SESSION_ENDED))

        # When / Then: the error names the session
        with pytest.raises(ConflictError, match=f"Simulation session {SESSION_ID} has ended. Start a new session."):
            simulations.simulate_tool_call(SESSION, tool_name="ping")


class TestEnd:
    @pytest.mark.parametrize(("url", "call", "ended_id"), END_CALLS)
    def test_end_sends_a_post_without_body_and_returns_none(
        self, respx_mock: MockRouter, url: str, call: Callable[[], object], ended_id: UUID
    ) -> None:
        # Given: an API that ends the run or the session, and returns its end state
        route = respx_mock.post(url).mock(return_value=httpx.Response(200, json=_end_body(ended_id)))

        # When: the run or the session ends twice
        results = [call(), call()]

        # Then: each call sends a POST without a body, and returns None
        assert results == [None, None]
        assert [sent.request.content for sent in route.calls] == [b"", b""]

    @pytest.mark.parametrize(("make_response", "error", "match"), END_RUN_ERROR_CASES)
    def test_end_run_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a run that cannot end
        respx_mock.post(RUN_END_URL).mock(return_value=make_response())

        # When / Then: the error is specific
        with pytest.raises(error, match=match):
            simulations.end_run(RUN)

    @pytest.mark.parametrize(("make_response", "error", "match"), END_SESSION_ERROR_CASES)
    def test_end_session_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a session that cannot end
        respx_mock.post(SESSION_END_URL).mock(return_value=make_response())

        # When / Then: the error is specific
        with pytest.raises(error, match=match):
            simulations.end_session(SESSION)

    @pytest.mark.parametrize(("make_body", "match"), END_CONTRACT_VIOLATIONS)
    @pytest.mark.parametrize(("url", "call", "ended_id"), END_CALLS)
    def test_end_contract_violations(
        self,
        respx_mock: MockRouter,
        url: str,
        call: Callable[[], object],
        ended_id: UUID,
        make_body: Callable[[UUID], Any],
        match: str,
    ) -> None:
        # Given: a success response that does not show the run or the session as ended
        respx_mock.post(url).mock(return_value=httpx.Response(200, json=make_body(ended_id)))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match=match):
            call()

    @pytest.mark.parametrize(("body", "match"), END_RUN_CONTRACT_VIOLATIONS)
    def test_end_run_contract_violations(self, respx_mock: MockRouter, body: dict[str, Any], match: str) -> None:
        # Given: a success response for the run's end that breaks the contract for sessions_ended
        respx_mock.post(RUN_END_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match=match):
            simulations.end_run(RUN)

    def test_session_end_does_not_require_sessions_ended(self, respx_mock: MockRouter) -> None:
        # Given: a session end response without sessions_ended, which only a run's end response has
        body = _end_body_without(SESSION_ID, "sessions_ended")
        respx_mock.post(SESSION_END_URL).mock(return_value=httpx.Response(200, json=body))

        # When: the session ends
        result = simulations.end_session(SESSION)

        # Then: the response is accepted
        assert result is None

    def test_new_session_is_retried_before_its_end(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API finds on the second request
        route = respx_mock.post(SESSION_END_URL).mock(
            side_effect=[_error(404, simulations._SESSION_NOT_FOUND), httpx.Response(200, json=_end_body(SESSION_ID))]
        )

        # When: the session ends
        simulations.end_session(SESSION)

        # Then: the SDK retried once
        assert route.call_count == 2

    def test_missing_session_end_raises_after_retries(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API never finds
        route = respx_mock.post(SESSION_END_URL).mock(return_value=_error(404, simulations._SESSION_NOT_FOUND))

        # When / Then: the SDK retries once per delay, then raises
        with pytest.raises(NotFoundError, match=f"Simulation session {SESSION_ID} was not found"):
            simulations.end_session(SESSION)
        assert route.call_count == 1 + len(simulations.SESSION_LOOKUP_RETRY_DELAYS_SECONDS)

    @pytest.mark.parametrize(("url", "call", "ended_id"), END_CALLS)
    def test_missing_run_end_is_not_retried(
        self, respx_mock: MockRouter, url: str, call: Callable[[], object], ended_id: UUID
    ) -> None:
        # Given: a run that does not exist
        route = respx_mock.post(url).mock(return_value=_error(404, simulations._RUN_NOT_FOUND))

        # When / Then: the SDK raises at once. A session end retries only a missing session, not a missing run.
        with pytest.raises(NotFoundError, match=f"Simulation run {RUN_ID} was not found"):
            call()
        assert route.call_count == 1

    def test_end_functions_reject_wrong_types(self, respx_mock: MockRouter) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: a session in place of a run, or a run in place of a session, fails locally without a request
        with pytest.raises(ValueError, match="run must be a SimulationRun"):
            simulations.end_run(SESSION)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="session must be a SimulationSession"):
            simulations.end_session(RUN)  # type: ignore[arg-type]
        assert len(respx_mock.calls) == sent_before


class TestAsync:
    @pytest.mark.asyncio
    async def test_async_flow_matches_sync_flow(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a scenario by name, a session that is visible on the second request, and a simulated tool
        _mock_names(respx_mock)
        respx_mock.post(SESSIONS_URL).mock(
            return_value=httpx.Response(200, json={"simulation_session_id": str(SESSION_ID)})
        )
        messages_route = respx_mock.post(MESSAGES_URL).mock(
            side_effect=[_error(404, simulations._SESSION_NOT_FOUND), httpx.Response(200, json=_message_body())]
        )
        respx_mock.post(TOOL_CALLS_URL).mock(
            return_value=httpx.Response(200, json={"return_type": "number", "return_value": 1})
        )

        # When: the async functions run one turn
        run = await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")
        session = await simulations.async_start_session(run)
        generated = await simulations.async_generate_message(session, messages=[])
        result = await simulations.async_simulate_tool_call(session, tool_name="count")

        # Then: each step returns the same models as the sync functions
        assert run == RUN
        assert session == SESSION
        assert generated.message.content == "Hi"
        assert messages_route.call_count == 2
        assert result == NumberToolResult(return_type="number", return_value=1)
        assert projects.call_count == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("body", "match"),
        [
            *(
                pytest.param(
                    {key: value for key, value in _run_body().items() if key != field},
                    f"{field}: missing",
                    id=f"missing-{field}",
                )
                for field in ("project_name", "scenario_name", "agent_stream_id", "agent_stream_name")
            ),
            *(
                pytest.param(
                    _run_body() | {field: str(OTHER_SCENARIO_ID)},
                    "project or scenario ID does not match",
                    id=f"mismatched-{field}",
                )
                for field in ("project_id", "scenario_id")
            ),
        ],
    )
    async def test_async_start_run_enforces_routing_contract(
        self, respx_mock: MockRouter, body: dict[str, Any], match: str
    ) -> None:
        # Given: a run response with missing or inconsistent routing metadata
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the async client rejects the response
        with pytest.raises(InvalidResponseError, match=match):
            await simulations.async_start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)

    @pytest.mark.asyncio
    async def test_async_names_are_cached(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a project and a scenario that exist by name
        query = _mock_names(respx_mock)

        # When: two runs start by name
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")
        await simulations.async_start_run(project_name="my-project", scenario_name="refund REQUEST")

        # Then: each name is resolved once
        assert projects.call_count == 1
        assert query.call_count == 1

    @pytest.mark.asyncio
    async def test_async_stale_scenario_is_retried_once(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a cached scenario ID that the API no longer knows
        other_runs = _mock_stale_scenario(respx_mock)
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts by the same name
        run = await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the run starts on the new scenario
        assert run.scenario_id == OTHER_SCENARIO_ID
        assert other_runs.call_count == 1

    @pytest.mark.asyncio
    async def test_async_stale_project_is_retried_once(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: a cached project ID that the API no longer knows
        other_runs = _mock_stale_project(respx_mock, projects)
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts for another scenario of the same project name
        run = await simulations.async_start_run(project_name="my-project", scenario_name="Other")

        # Then: the project name is resolved again
        assert run.project_id == OTHER_PROJECT_ID
        assert other_runs.call_count == 1

    @pytest.mark.asyncio
    async def test_async_unknown_scenario_name_raises(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: no scenario with the name
        respx_mock.post(QUERY_URL).mock(return_value=httpx.Response(200, json=_scenarios_body()))

        # When / Then: the run fails with a not-found error
        with pytest.raises(NotFoundError, match='Scenario "Missing" was not found'):
            await simulations.async_start_run(project_name="my-project", scenario_name="Missing")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_response", "error", "match"), START_RUN_ERROR_CASES)
    async def test_async_start_run_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: an API failure
        respx_mock.post(RUNS_URL).mock(return_value=make_response())

        # When / Then: the async function raises the same error as the sync function
        with pytest.raises(error, match=match):
            await simulations.async_start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_response", "error", "match"), START_SESSION_ERROR_CASES)
    async def test_async_start_session_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a run that cannot start a session
        respx_mock.post(SESSIONS_URL).mock(return_value=make_response())

        # When / Then: the async function raises the same error as the sync function
        with pytest.raises(error, match=match):
            await simulations.async_start_session(RUN)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_response", "error", "match"), GENERATE_MESSAGE_ERROR_CASES)
    async def test_async_generate_message_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a session whose next message fails
        respx_mock.post(MESSAGES_URL).mock(return_value=make_response())

        # When / Then: the async function raises the same error as the sync function
        with pytest.raises(error, match=match):
            await simulations.async_generate_message(SESSION, messages=[])

    @pytest.mark.asyncio
    async def test_async_missing_session_raises_after_retries(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API never finds
        route = respx_mock.post(MESSAGES_URL).mock(return_value=_error(404, simulations._SESSION_NOT_FOUND))

        # When / Then: the SDK retries once per delay, then raises
        with pytest.raises(NotFoundError, match=f"Simulation session {SESSION_ID} was not found"):
            await simulations.async_generate_message(SESSION, messages=[])
        assert route.call_count == 1 + len(simulations.SESSION_LOOKUP_RETRY_DELAYS_SECONDS)

    @pytest.mark.asyncio
    async def test_async_tool_call_retries_new_session(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API finds on the second request
        route = respx_mock.post(TOOL_CALLS_URL).mock(
            side_effect=[
                _error(404, simulations._SESSION_NOT_FOUND),
                httpx.Response(200, json={"return_type": "string", "return_value": "ok"}),
            ]
        )

        # When: a tool call is simulated
        result = await simulations.async_simulate_tool_call(SESSION, tool_name="ping")

        # Then: the SDK retried once
        assert route.call_count == 2
        assert result == StringToolResult(return_type="string", return_value="ok")

    @pytest.mark.asyncio
    async def test_async_validation_error_hides_echoed_input(self, respx_mock: MockRouter) -> None:
        # Given: a 422 response that echoes the input
        detail = [{"loc": ["body", "tool_name"], "msg": "Field required", "input": "SECRET ARGUMENT"}]
        respx_mock.post(TOOL_CALLS_URL).mock(return_value=_error(422, detail=detail))

        # When / Then: the error text holds SDK text only
        with pytest.raises(BadRequestError, match=r"rejected the request to \S+/tool_calls\.") as raised:
            await simulations.async_simulate_tool_call(SESSION, tool_name="ping")
        assert "SECRET ARGUMENT" not in str(raised.value)
        assert "tool_name" not in str(raised.value)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("body", "match"), MESSAGE_CONTRACT_VIOLATIONS)
    async def test_async_message_contract_violations(
        self, respx_mock: MockRouter, body: dict[str, Any], match: str
    ) -> None:
        # Given: a success response that breaks the message contract
        respx_mock.post(MESSAGES_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match=match):
            await simulations.async_generate_message(SESSION, messages=[])

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("body", "expected"), TOOL_RESULT_CASES)
    async def test_async_each_result_type_is_returned(
        self, respx_mock: MockRouter, body: dict[str, Any], expected: object
    ) -> None:
        # Given: a simulated tool result
        respx_mock.post(TOOL_CALLS_URL).mock(return_value=httpx.Response(200, json=body))

        # When: a tool call is simulated
        result = await simulations.async_simulate_tool_call(SESSION, tool_name="lookup_order")

        # Then: the result has the matching public type
        assert result == expected
        assert type(result) is type(expected)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("body", TOOL_RESULT_CONTRACT_VIOLATIONS)
    async def test_async_result_contract_violations(self, respx_mock: MockRouter, body: dict[str, Any]) -> None:
        # Given: a tool result that breaks the contract
        respx_mock.post(TOOL_CALLS_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match="tool_calls"):
            await simulations.async_simulate_tool_call(SESSION, tool_name="ping")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("kwargs", "match"), INVALID_START_RUN_ARGUMENTS)
    async def test_async_start_run_rejects_invalid_inputs(
        self, respx_mock: MockRouter, kwargs: dict[str, Any], match: str
    ) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid inputs raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            await simulations.async_start_run(**kwargs)
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.asyncio
    async def test_async_start_session_rejects_wrong_type(self, respx_mock: MockRouter) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: a session object in place of a run fails locally, without a request
        with pytest.raises(ValueError, match="run must be a SimulationRun"):
            await simulations.async_start_session(SESSION)  # type: ignore[arg-type]
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("messages", "match"), INVALID_MESSAGES)
    async def test_async_generate_message_rejects_invalid_messages(
        self, respx_mock: MockRouter, messages: Any, match: str
    ) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid messages raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            await simulations.async_generate_message(SESSION, messages=messages)
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.asyncio
    async def test_async_generate_message_rejects_wrong_session_type(self, respx_mock: MockRouter) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: a run object in place of a session fails locally, without a request
        with pytest.raises(ValueError, match="session must be a SimulationSession"):
            await simulations.async_generate_message(RUN, messages=[])  # type: ignore[arg-type]
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("kwargs", "match"), INVALID_TOOL_CALL_ARGUMENTS)
    async def test_async_simulate_tool_call_rejects_invalid_inputs(
        self, respx_mock: MockRouter, kwargs: dict[str, Any], match: str
    ) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: invalid inputs raise ValueError, without a request
        with pytest.raises(ValueError, match=match):
            await simulations.async_simulate_tool_call(SESSION, **kwargs)
        assert len(respx_mock.calls) == sent_before

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("url", "call", "ended_id"), ASYNC_END_CALLS)
    async def test_async_end_returns_none(
        self, respx_mock: MockRouter, url: str, call: Callable[[], Awaitable[object]], ended_id: UUID
    ) -> None:
        # Given: an API that ends the run or the session
        route = respx_mock.post(url).mock(return_value=httpx.Response(200, json=_end_body(ended_id)))

        # When: the run or the session ends
        result = await call()

        # Then: the call sent one POST without a body, and returned None
        assert result is None
        assert route.calls.last.request.content == b""

    @pytest.mark.asyncio
    async def test_async_end_session_retries_new_session(self, respx_mock: MockRouter) -> None:
        # Given: a session that the API finds on the second request
        route = respx_mock.post(SESSION_END_URL).mock(
            side_effect=[_error(404, simulations._SESSION_NOT_FOUND), httpx.Response(200, json=_end_body(SESSION_ID))]
        )

        # When: the session ends
        await simulations.async_end_session(SESSION)

        # Then: the SDK retried once
        assert route.call_count == 2

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_response", "error", "match"), END_RUN_ERROR_CASES)
    async def test_async_end_run_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a run that cannot end
        respx_mock.post(RUN_END_URL).mock(return_value=make_response())

        # When / Then: the async function raises the same error as the sync function
        with pytest.raises(error, match=match):
            await simulations.async_end_run(RUN)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_response", "error", "match"), END_SESSION_ERROR_CASES)
    async def test_async_end_session_errors(
        self, respx_mock: MockRouter, make_response: ResponseFactory, error: type[Exception], match: str
    ) -> None:
        # Given: a session that cannot end
        respx_mock.post(SESSION_END_URL).mock(return_value=make_response())

        # When / Then: the async function raises the same error as the sync function
        with pytest.raises(error, match=match):
            await simulations.async_end_session(SESSION)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("make_body", "match"), END_CONTRACT_VIOLATIONS)
    @pytest.mark.parametrize(("url", "call", "ended_id"), ASYNC_END_CALLS)
    async def test_async_end_contract_violations(
        self,
        respx_mock: MockRouter,
        url: str,
        call: Callable[[], Awaitable[object]],
        ended_id: UUID,
        make_body: Callable[[UUID], Any],
        match: str,
    ) -> None:
        # Given: a success response that does not show the run or the session as ended
        respx_mock.post(url).mock(return_value=httpx.Response(200, json=make_body(ended_id)))

        # When / Then: the response is rejected
        with pytest.raises(InvalidResponseError, match=match):
            await call()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("body", "match"), END_RUN_CONTRACT_VIOLATIONS)
    async def test_async_end_run_contract_violations(
        self, respx_mock: MockRouter, body: dict[str, Any], match: str
    ) -> None:
        # Given: a success response for the run's end that breaks the contract for sessions_ended
        respx_mock.post(RUN_END_URL).mock(return_value=httpx.Response(200, json=body))

        # When / Then: the async function rejects the response, as the sync function does
        with pytest.raises(InvalidResponseError, match=match):
            await simulations.async_end_run(RUN)

    @pytest.mark.asyncio
    async def test_async_end_functions_reject_wrong_types(self, respx_mock: MockRouter) -> None:
        # Given: the requests sent so far
        sent_before = len(respx_mock.calls)

        # When / Then: a session in place of a run, or a run in place of a session, fails locally without a request
        with pytest.raises(ValueError, match="run must be a SimulationRun"):
            await simulations.async_end_run(SESSION)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="session must be a SimulationSession"):
            await simulations.async_end_session(RUN)  # type: ignore[arg-type]
        assert len(respx_mock.calls) == sent_before


class TestLogging:
    def test_debug_logs_cache_lookups_and_statuses(
        self, respx_mock: MockRouter, projects: Any, enable_galileo_logging: None, caplog: pytest.LogCaptureFixture
    ) -> None:
        # Given: a project and a scenario that exist by name
        _mock_names(respx_mock)

        # When: two runs start by name
        with caplog.at_level(logging.DEBUG, logger="splunk_ao.simulations"):
            simulations.start_run(project_name="my-project", scenario_name="Refund request")
            simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the debug log shows each cache lookup and each response status
        assert [record.getMessage() for record in caplog.records if record.name == "splunk_ao.simulations"] == [
            "Simulation name cache miss for the project name.",
            "Simulation API request to /projects returned HTTP 200.",
            "Simulation name cache miss for the scenario name.",
            "Simulation API request to /projects/{project_id}/scenarios/query returned HTTP 200.",
            "Simulation API request to /projects/{project_id}/scenarios/{scenario_id}/runs returned HTTP 200.",
            "Simulation name cache hit for the project name.",
            "Simulation name cache hit for the scenario name.",
            "Simulation API request to /projects/{project_id}/scenarios/{scenario_id}/runs returned HTTP 200.",
        ]

    def test_debug_logs_each_retry_attempt_without_content(
        self, respx_mock: MockRouter, enable_galileo_logging: None, caplog: pytest.LogCaptureFixture
    ) -> None:
        # Given: a session that the API finds on the third request
        respx_mock.post(MESSAGES_URL).mock(
            side_effect=[
                _error(404, simulations._SESSION_NOT_FOUND),
                _error(404, simulations._SESSION_NOT_FOUND),
                httpx.Response(200, json=_message_body("SECRET REPLY")),
            ]
        )

        # When: a message is generated from a conversation with private content
        with caplog.at_level(logging.DEBUG, logger="splunk_ao.simulations"):
            simulations.generate_message(SESSION, messages=[Message(role="user", content="SECRET PROMPT")])

        # Then: the debug log numbers each retry, and holds no message content
        route = simulations._GENERATE_MESSAGE_ROUTE
        retries = [record.getMessage() for record in caplog.records if "Retry" in record.getMessage()]
        assert retries == [
            f"The simulation session is not visible yet. Retry 1 of 3 for {route} after 0.0 seconds.",
            f"The simulation session is not visible yet. Retry 2 of 3 for {route} after 0.0 seconds.",
        ]
        assert "SECRET" not in caplog.text


class TestCacheLifecycle:
    def test_new_configuration_starts_with_empty_name_caches(self, respx_mock: MockRouter, projects: Any) -> None:
        # Given: names cached for the active configuration
        _mock_names(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")
        first = SplunkAOConfig.get().api_client
        assert simulations._name_caches(first).projects.get(("my-project",)) == PROJECT_ID

        # When: SplunkAOConfig.get(**kwargs) builds a configuration with other credentials, without reset()
        with fast_config_validation():
            second = SplunkAOConfig.get(console_url="http://fake.test:8088", api_key="api-other-key").api_client

        # Then: the new client has empty caches, and the old client keeps its own
        assert second is not first
        assert simulations._name_caches(second).projects.get(("my-project",)) is None
        assert simulations._name_caches(second).scenarios.get((str(PROJECT_ID), "refund request")) is None
        assert simulations._name_caches(first).projects.get(("my-project",)) == PROJECT_ID

    def test_credentials_on_one_host_do_not_share_cached_names(
        self, respx_mock: MockRouter, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: two O11y credential sets on one host, each with its own project named "my-project"
        host = "https://api.lab0.observability.splunkcloud.com"
        clients = {
            token: O11yApiClient(host=host, o11y_token=SecretStr(token), jwt_token=SecretStr(""))
            for token in ("token-a", "token-b")
        }
        lookups: dict[str, Any] = {}
        runs: dict[str, Any] = {}
        for token, project_id in (("token-a", PROJECT_ID), ("token-b", OTHER_PROJECT_ID)):
            lookups[token] = respx_mock.get(f"{host}/ao/api/projects", headers={"X-SF-Token": token}).mock(
                return_value=httpx.Response(200, json=_projects_body(project_id))
            )
            runs[token] = respx_mock.post(
                f"{host}/ao/api/projects/{project_id}/scenarios/{SCENARIO_ID}/runs", headers={"X-SF-Token": token}
            ).mock(return_value=httpx.Response(200, json=_run_body(project_id=project_id)))
        active = ["token-a"]
        monkeypatch.setattr(simulations, "_api_client", lambda: clients[active[0]])

        # When: each credential set starts a run for the same project name
        first = simulations.start_run(project_name="my-project", scenario_id=SCENARIO_ID)
        active[0] = "token-b"
        second = simulations.start_run(project_name="my-project", scenario_id=SCENARIO_ID)

        # Then: each credential set looks up the name and starts the run in its own project, with its own client
        assert (first.project_id, second.project_id) == (PROJECT_ID, OTHER_PROJECT_ID)
        assert [lookups[token].call_count for token in ("token-a", "token-b")] == [1, 1]
        assert [runs[token].call_count for token in ("token-a", "token-b")] == [1, 1]

    def test_cache_evicts_least_recently_used_entry(self) -> None:
        # Given: a cache with room for two entries
        cache = simulations._TTLCache(max_entries=2)
        cache.put(("a",), PROJECT_ID)
        cache.put(("b",), SCENARIO_ID)
        assert cache.get(("a",)) == PROJECT_ID

        # When: a third entry is stored
        cache.put(("c",), RUN_ID)

        # Then: the least recently used entry is evicted
        assert cache.get(("b",)) is None
        assert cache.get(("a",)) == PROJECT_ID
        assert cache.get(("c",)) == RUN_ID
