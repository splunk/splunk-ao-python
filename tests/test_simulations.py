import asyncio
import json
import logging
from collections.abc import Callable, Generator
from functools import partial
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid1

import httpx
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import SecretStr, ValidationError
from respx import MockRouter

from splunk_ao import config as sdk_config
from splunk_ao import log, simulations, splunk_ao_context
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

QUERY_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/query"
RUNS_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/{SCENARIO_ID}/runs"
OTHER_RUNS_URL = f"{BASE_URL}/projects/{PROJECT_ID}/scenarios/{OTHER_SCENARIO_ID}/runs"
OTHER_PROJECT_QUERY_URL = f"{BASE_URL}/projects/{OTHER_PROJECT_ID}/scenarios/query"
OTHER_PROJECT_RUNS_URL = f"{BASE_URL}/projects/{OTHER_PROJECT_ID}/scenarios/{OTHER_SCENARIO_ID}/runs"
SESSIONS_URL = f"{RUNS_URL}/{RUN_ID}/sessions"
MESSAGES_URL = f"{SESSIONS_URL}/{SESSION_ID}/messages"
TOOL_CALLS_URL = f"{SESSIONS_URL}/{SESSION_ID}/tool_calls"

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


def _scenarios_body(*scenarios: tuple[UUID, str]) -> dict[str, Any]:
    return {"scenarios": [{"id": str(scenario_id), "name": name} for scenario_id, name in scenarios]}


def _message_body(content: object = "Hi", *, conversation_ended: object = False) -> dict[str, Any]:
    return {"message": {"role": "user", "content": content}, "conversation_ended": conversation_ended}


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


def _mock_stale_project(respx_mock: MockRouter, resolve_project: MagicMock) -> Any:
    """Mock a project that is recreated after the first run starts. Return the route for the new project's runs."""
    resolve_project.side_effect = [SimpleNamespace(id=str(PROJECT_ID)), SimpleNamespace(id=str(OTHER_PROJECT_ID))]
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
    pytest.param(partial(_error, 422), BadRequestError, "runs: Request failed", id="422-with-string-detail"),
    pytest.param(partial(_error, 400, detail="Bad filter."), BadRequestError, "Bad filter.", id="bad-request"),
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
        "messages: The selected model integration is unavailable",
        id="forwarded-runners-error",
    ),
    pytest.param(
        partial(_error, 502, 7003, detail="Could not connect to the simulation actor service."),
        ServerError,
        "messages: Could not connect to the simulation actor service",
        id="actor-unreachable",
    ),
    pytest.param(
        partial(_error, 504, 7004, detail="Actor inference timed out."),
        ServerError,
        "messages: Actor inference timed out",
        id="actor-timed-out",
    ),
    pytest.param(
        partial(_error, 502, 7005, detail="The simulation actor service returned an unexpected response."),
        ServerError,
        "messages: The simulation actor service returned an unexpected response",
        id="actor-unexpected-response",
    ),
    pytest.param(
        partial(_error, 503, detail="Internal details."),
        ServerError,
        r"failed to process the request to \S+/messages\. \(HTTP 503\)$",
        id="server-error-without-code-omits-detail",
    ),
]

INVALID_START_RUN_ARGUMENTS = [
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


@pytest.fixture(autouse=True)
def isolated_simulation_state(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    # Given: empty name caches and session retries that do not sleep
    simulations._clear_name_caches()
    monkeypatch.setattr(simulations, "SESSION_LOOKUP_RETRY_DELAYS_SECONDS", (0.0, 0.0, 0.0))
    yield
    simulations._clear_name_caches()


@pytest.fixture
def resolve_project(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    resolver = MagicMock(return_value=SimpleNamespace(id=str(PROJECT_ID)))
    monkeypatch.setattr(simulations, "_resolve_project", resolver)
    return resolver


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

    def test_ids_of_any_uuid_version_are_accepted(self, respx_mock: MockRouter) -> None:
        # Given: version 1 IDs for the project, the scenario, the run and the session
        project_id, scenario_id, run_id, session_id = uuid1(), uuid1(), uuid1(), uuid1()
        runs_url = f"{BASE_URL}/projects/{project_id}/scenarios/{scenario_id}/runs"
        respx_mock.post(runs_url).mock(
            return_value=httpx.Response(
                200, json=_run_body(run_id=run_id, project_id=project_id, scenario_id=scenario_id)
            )
        )
        respx_mock.post(f"{runs_url}/{run_id}/sessions").mock(
            return_value=httpx.Response(200, json={"simulation_session_id": str(session_id)})
        )

        # When: a run and a session start
        run = simulations.start_run(project_id=str(project_id), scenario_id=scenario_id)
        session = simulations.start_session(run)

        # Then: the SDK sends and returns each ID unchanged
        assert (run.project_id, run.scenario_id, run.simulation_run_id) == (project_id, scenario_id, run_id)
        assert session.simulation_session_id == session_id

    def test_start_run_defaults_to_local_and_omits_agent_version(self, respx_mock: MockRouter) -> None:
        # Given: a scenario
        route = respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without optional arguments, and with started_via as a plain string
        simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID, started_via="local")

        # Then: each body names the local origin only, and the enum is a str enum
        assert _sent_json(route, 0) == _sent_json(route, 1) == {"started_via": "local"}
        assert str(StartedVia.LOCAL) == "local"

    def test_start_run_resolves_names_once_per_cache_ttl(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: a project and a scenario that exist by name
        query = _mock_names(respx_mock)

        # When: two runs start by name, with a different case and spacing the second time
        first = simulations.start_run(project_name="my-project", scenario_name="Refund request")
        second = simulations.start_run(project_name="my-project", scenario_name="  REFUND request ")

        # Then: each name is resolved once, with a case-insensitive exact-match filter
        assert first.scenario_id == second.scenario_id == SCENARIO_ID
        resolve_project.assert_called_once_with(None, "my-project")
        assert query.call_count == 1
        assert _sent_json(query) == {
            "filters": [{"name": "name", "operator": "eq", "value": "Refund request", "case_sensitive": False}]
        }
        assert query.calls.last.request.url.params["limit"] == "2"

    def test_start_run_resolves_names_again_after_ttl(
        self, respx_mock: MockRouter, resolve_project: MagicMock, monkeypatch: pytest.MonkeyPatch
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
        assert resolve_project.call_count == 2
        assert query.call_count == 2

    def test_changed_ttl_applies_at_next_lookup(
        self, respx_mock: MockRouter, resolve_project: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: names cached under the default TTL
        query = _mock_names(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: the TTL changes to zero, and a run starts by name again
        monkeypatch.setattr(simulations, "NAME_CACHE_TTL_SECONDS", 0.0)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the cached entries no longer apply
        assert resolve_project.call_count == 2
        assert query.call_count == 2

    def test_stale_cached_scenario_is_evicted_and_retried_once(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: a cached scenario ID that the API no longer knows, because the scenario was recreated
        other_runs = _mock_stale_scenario(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts by the same name
        run = simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the name is resolved again, and the run starts on the new scenario
        assert run.scenario_id == OTHER_SCENARIO_ID
        assert other_runs.call_count == 1

    def test_stale_cached_project_on_scenario_query_is_evicted(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: a cached project ID that the API no longer knows
        other_runs = _mock_stale_project(respx_mock, resolve_project)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts for another scenario of the same project name
        run = simulations.start_run(project_name="my-project", scenario_name="Other")

        # Then: the project name is resolved again
        assert resolve_project.call_count == 2
        assert run.project_id == OTHER_PROJECT_ID
        assert other_runs.call_count == 1

    def test_not_found_for_explicit_id_is_not_retried(self, respx_mock: MockRouter) -> None:
        # Given: a scenario ID that does not exist
        route = respx_mock.post(RUNS_URL).mock(return_value=_error(404, simulations._SCENARIO_NOT_FOUND))

        # When / Then: the run fails at once with a specific message
        with pytest.raises(NotFoundError, match=f"Scenario {SCENARIO_ID} was not found"):
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        assert route.call_count == 1

    def test_unknown_scenario_name_raises_and_is_not_cached(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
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
        self, respx_mock: MockRouter, resolve_project: MagicMock, scenarios: tuple[tuple[UUID, str], ...], reason: str
    ) -> None:
        # Given: a scenario query response that breaks the name filter contract
        respx_mock.post(QUERY_URL).mock(return_value=httpx.Response(200, json=_scenarios_body(*scenarios)))

        # When / Then: the lookup raises a contract error
        with pytest.raises(InvalidResponseError, match=reason):
            simulations.start_run(project_name="my-project", scenario_name="Refund request")

    def test_start_run_uses_project_from_environment(
        self, respx_mock: MockRouter, resolve_project: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Given: SPLUNK_AO_PROJECT_ID in the environment
        monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", str(PROJECT_ID))
        route = respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without project arguments
        run = simulations.start_run(scenario_id=SCENARIO_ID)

        # Then: the environment project ID is used, without a name lookup
        assert run.project_id == PROJECT_ID
        assert route.call_count == 1
        resolve_project.assert_not_called()

    def test_start_run_uses_project_name_from_environment(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: SPLUNK_AO_PROJECT=test-project from the test configuration
        respx_mock.post(RUNS_URL).mock(return_value=httpx.Response(200, json=_run_body()))

        # When: a run starts without project arguments
        simulations.start_run(scenario_id=SCENARIO_ID)

        # Then: the environment project name is resolved
        resolve_project.assert_called_once_with(None, "test-project")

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

    def test_validation_error_reports_location_and_message_only(self, respx_mock: MockRouter) -> None:
        # Given: a 422 response that echoes the input
        detail = [{"loc": ["body", "messages", 0, "role"], "msg": "Input should be 'user'", "input": "SECRET PROMPT"}]
        respx_mock.post(MESSAGES_URL).mock(return_value=_error(422, detail=detail))

        # When: a message is generated
        with pytest.raises(BadRequestError) as raised:
            simulations.generate_message(SESSION, messages=[])

        # Then: the error text names the location and message, never the echoed input
        assert "body.messages.0.role: Input should be 'user'" in str(raised.value)
        assert "SECRET PROMPT" not in str(raised.value)

    def test_error_text_never_holds_the_response_body(self, respx_mock: MockRouter) -> None:
        # Given: an error body with user content outside the detail
        respx_mock.post(RUNS_URL).mock(
            return_value=httpx.Response(500, json={"detail": "boom", "echo": "SECRET PROMPT"})
        )

        # When / Then: the error text omits the body, and the raw body stays available
        with pytest.raises(ServerError) as raised:
            simulations.start_run(project_id=PROJECT_ID, scenario_id=SCENARIO_ID)
        assert "SECRET PROMPT" not in str(raised.value)
        assert b"SECRET PROMPT" in raised.value.content

    def test_forbidden_scenario_query_names_read_permission(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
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
        build_exporter = MagicMock(return_value=sdk_exporter)
        monkeypatch.setattr(logger_module, "build_o11y_exporter", build_exporter)
        monkeypatch.setattr(logger_module, "build_span_sink", build_span_sink)
        processor_exporter = InMemorySpanExporter()
        provider = TracerProvider()
        provider.add_span_processor(
            SplunkAOSpanProcessor(_exporter=processor_exporter, SpanProcessor=SimpleSpanProcessor)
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

        # Then: the logger uses the scenario names and both paths tag only the first operation
        routing = build_exporter.call_args.args[1]
        assert routing.project_name == SESSION.project_name
        assert routing.agent_stream_name == SESSION.agent_stream_name
        assert build_exporter.call_count == 1
        for exporter in (sdk_exporter, processor_exporter):
            simulated, ordinary = exporter.get_finished_spans()
            assert simulated.attributes["gen_ai.conversation.id"] == str(SESSION_ID)
            assert simulated.attributes["splunk_ao.simulation.run_id"] == str(RUN_ID)
            assert simulated.attributes["splunk_ao.simulation.scenario_id"] == str(SCENARIO_ID)
            assert "gen_ai.conversation.id" not in ordinary.attributes
            assert "splunk_ao.simulation.run_id" not in ordinary.attributes
            assert "splunk_ao.simulation.scenario_id" not in ordinary.attributes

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


class TestAsync:
    @pytest.mark.asyncio
    async def test_async_flow_matches_sync_flow(self, respx_mock: MockRouter, resolve_project: MagicMock) -> None:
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
        resolve_project.assert_called_once_with(None, "my-project")

    @pytest.mark.asyncio
    async def test_async_names_are_cached(self, respx_mock: MockRouter, resolve_project: MagicMock) -> None:
        # Given: a project and a scenario that exist by name
        query = _mock_names(respx_mock)

        # When: two runs start by name
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")
        await simulations.async_start_run(project_name="my-project", scenario_name="refund REQUEST")

        # Then: each name is resolved once
        resolve_project.assert_called_once()
        assert query.call_count == 1

    @pytest.mark.asyncio
    async def test_async_stale_scenario_is_retried_once(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: a cached scenario ID that the API no longer knows
        other_runs = _mock_stale_scenario(respx_mock)
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts by the same name
        run = await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # Then: the run starts on the new scenario
        assert run.scenario_id == OTHER_SCENARIO_ID
        assert other_runs.call_count == 1

    @pytest.mark.asyncio
    async def test_async_stale_project_is_retried_once(
        self, respx_mock: MockRouter, resolve_project: MagicMock
    ) -> None:
        # Given: a cached project ID that the API no longer knows
        other_runs = _mock_stale_project(respx_mock, resolve_project)
        await simulations.async_start_run(project_name="my-project", scenario_name="Refund request")

        # When: a run starts for another scenario of the same project name
        run = await simulations.async_start_run(project_name="my-project", scenario_name="Other")

        # Then: the project name is resolved again
        assert run.project_id == OTHER_PROJECT_ID
        assert other_runs.call_count == 1

    @pytest.mark.asyncio
    async def test_async_unknown_scenario_name_raises(self, respx_mock: MockRouter, resolve_project: MagicMock) -> None:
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

        # When / Then: the error text omits the echoed input
        with pytest.raises(BadRequestError) as raised:
            await simulations.async_simulate_tool_call(SESSION, tool_name="ping")
        assert "body.tool_name: Field required" in str(raised.value)
        assert "SECRET ARGUMENT" not in str(raised.value)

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


class TestLogging:
    def test_debug_logs_cache_lookups_and_statuses(
        self,
        respx_mock: MockRouter,
        resolve_project: MagicMock,
        enable_galileo_logging: None,
        caplog: pytest.LogCaptureFixture,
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
    def test_config_reset_clears_name_caches(self, respx_mock: MockRouter, resolve_project: MagicMock) -> None:
        # Given: cached project and scenario names
        _mock_names(respx_mock)
        simulations.start_run(project_name="my-project", scenario_name="Refund request")
        host = str(SplunkAOConfig.get().api_client.host)
        assert simulations._project_ids.get((host, "my-project")) == PROJECT_ID

        # When: the SDK configuration is reset
        SplunkAOConfig.get().reset()

        # Then: no cached name survives the reset
        assert simulations._project_ids.get((host, "my-project")) is None
        assert simulations._scenario_ids.get((host, str(PROJECT_ID), "refund request")) is None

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

    def test_cache_registers_reset_hook_on_first_store(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Given: no registered reset hooks
        monkeypatch.setattr(sdk_config, "_reset_hooks", [])

        # When: the cache is only read
        simulations._project_ids.get(("host", "name"))

        # Then: no hook is registered until a value is stored, and the hook is registered once
        assert sdk_config._reset_hooks == []
        simulations._project_ids.put(("host", "name"), PROJECT_ID)
        simulations._scenario_ids.put(("host", "project", "name"), SCENARIO_ID)
        assert sdk_config._reset_hooks == [simulations._clear_name_caches]
