import threading
import time
from unittest.mock import Mock, patch

import pytest

from splunk_ao.config import SplunkAOConfig
from splunk_ao.deployment import DeploymentMode
from splunk_ao.exporter.config import RoutingAttrs
from splunk_ao.exporter.routing_resolution import (
    _FAILURE_CACHE_TTL_SECONDS,
    _reset_caches_for_tests,
    resolve_missing_routing_ids,
)


@pytest.fixture(autouse=True)
def reset_routing_resolution_caches(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPLUNK_AO_RESOLVE_ROUTING_IDS", "true")
    _reset_caches_for_tests()
    yield
    _reset_caches_for_tests()


@pytest.fixture
def mock_projects():
    with patch("splunk_ao.exporter.routing_resolution.Projects") as mock:
        yield mock.return_value


@pytest.fixture
def mock_agent_streams():
    with patch("splunk_ao.exporter.routing_resolution.AgentStreams") as mock:
        yield mock.return_value


def _join_lookups() -> None:
    for worker in threading.enumerate():
        if worker.name == "splunk-ao-routing-ids":
            worker.join(5)


def _after_failure_ttl():
    later = time.monotonic() + _FAILURE_CACHE_TTL_SECONDS + 1
    return patch("splunk_ao.exporter.routing_resolution.time", **{"monotonic.return_value": later})


def test_resolves_ids_and_keeps_names(mock_projects: Mock, mock_agent_streams: Mock) -> None:
    mock_projects.get.return_value = Mock(id="project-id")
    mock_agent_streams.get.return_value = Mock(id="stream-id")

    result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj", agent_stream_name="stream"))

    assert result == RoutingAttrs(
        project_name="proj", project_id="project-id", agent_stream_name="stream", agent_stream_id="stream-id"
    )
    mock_agent_streams.get.assert_called_once_with(name="stream", project_id="project-id")


@pytest.mark.parametrize("routing", [RoutingAttrs(project_id="pid", agent_stream_id="sid"), RoutingAttrs()])
def test_no_lookup_when_nothing_to_resolve(routing: RoutingAttrs, mock_projects: Mock) -> None:
    assert resolve_missing_routing_ids(routing) == routing
    mock_projects.get.assert_not_called()


@pytest.mark.parametrize("outcome", [{"side_effect": RuntimeError("401")}, {"return_value": None}])
def test_project_failure_keeps_name_only_routing(outcome: dict, mock_projects: Mock, mock_agent_streams: Mock) -> None:
    mock_projects.get.configure_mock(**outcome)
    routing = RoutingAttrs(project_name="proj", agent_stream_name="stream")

    assert resolve_missing_routing_ids(routing) == routing
    mock_agent_streams.get.assert_not_called()


def test_agent_stream_failure_keeps_resolved_project(mock_projects: Mock, mock_agent_streams: Mock) -> None:
    mock_projects.get.return_value = Mock(id="project-id")
    mock_agent_streams.get.side_effect = RuntimeError("boom")

    result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj", agent_stream_name="stream"))

    assert (result.project_id, result.agent_stream_id) == ("project-id", None)


def test_skips_agent_stream_for_experiment_routing(mock_projects: Mock, mock_agent_streams: Mock) -> None:
    mock_projects.get.return_value = Mock(id="project-id")

    resolve_missing_routing_ids(RoutingAttrs(project_name="proj", agent_stream_name="stream", experiment_id="exp"))

    mock_agent_streams.get.assert_not_called()


class TestTimeout:
    def test_slow_lookup_keeps_name_only_routing(self, mock_projects: Mock) -> None:
        release = threading.Event()
        mock_projects.get.side_effect = lambda **_: release.wait(5) and Mock(id="late-id")
        routing = RoutingAttrs(project_name="proj")

        try:
            assert resolve_missing_routing_ids(routing, timeout=0.01) == routing
        finally:
            release.set()

    def test_slow_lookup_fills_the_cache_once_it_finishes(self, mock_projects: Mock) -> None:
        release = threading.Event()
        mock_projects.get.side_effect = lambda **_: release.wait(5) and Mock(id="late-id")
        routing = RoutingAttrs(project_name="proj")

        resolve_missing_routing_ids(routing, timeout=0.01)
        release.set()
        _join_lookups()
        result = resolve_missing_routing_ids(routing)

        assert (result.project_id, mock_projects.get.call_count) == ("late-id", 1)

    def test_caller_during_a_running_lookup_does_not_wait_or_start_another(self, mock_projects: Mock) -> None:
        release = threading.Event()
        mock_projects.get.side_effect = lambda **_: release.wait(5) and Mock(id="late-id")
        routing = RoutingAttrs(project_name="proj")

        try:
            resolve_missing_routing_ids(routing, timeout=0.01)
            started = time.monotonic()
            assert resolve_missing_routing_ids(routing, timeout=5) == routing
            assert time.monotonic() - started < 1
        finally:
            release.set()
            _join_lookups()

        assert mock_projects.get.call_count == 1


def test_running_lookup_does_not_hold_up_another_destination(mock_agent_streams: Mock) -> None:
    release = threading.Event()

    def get(*, name: str, project_id: str) -> Mock:
        if project_id == "pA":
            release.wait(5)
        return Mock(id=f"{project_id}-stream")

    mock_agent_streams.get.side_effect = get
    try:
        resolve_missing_routing_ids(RoutingAttrs(project_id="pA", agent_stream_name="s"), timeout=0.01)
        result = resolve_missing_routing_ids(RoutingAttrs(project_id="pB", agent_stream_name="s"))
    finally:
        release.set()
        _join_lookups()

    assert result.agent_stream_id == "pB-stream"


def test_no_lookup_when_the_opt_in_is_off(mock_projects: Mock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SPLUNK_AO_RESOLVE_ROUTING_IDS")
    routing = RoutingAttrs(project_name="proj")

    assert resolve_missing_routing_ids(routing) == routing
    mock_projects.get.assert_not_called()


class TestCaching:
    def test_success_is_cached(self, mock_projects: Mock) -> None:
        mock_projects.get.return_value = Mock(id="project-id")

        resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))
        resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert mock_projects.get.call_count == 1

    def test_agent_stream_cache_is_per_project(self, mock_projects: Mock, mock_agent_streams: Mock) -> None:
        mock_projects.get.side_effect = [Mock(id="project-a"), Mock(id="project-b")]
        mock_agent_streams.get.side_effect = [Mock(id="stream-in-a"), Mock(id="stream-in-b")]

        a = resolve_missing_routing_ids(RoutingAttrs(project_name="a", agent_stream_name="shared"))
        b = resolve_missing_routing_ids(RoutingAttrs(project_name="b", agent_stream_name="shared"))

        assert (a.agent_stream_id, b.agent_stream_id) == ("stream-in-a", "stream-in-b")

    def test_failure_is_retried_after_ttl(self, mock_projects: Mock) -> None:
        mock_projects.get.side_effect = [None, Mock(id="project-id")]

        resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))
        with _after_failure_ttl():
            result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert result.project_id == "project-id"

    def test_cache_is_dropped_when_config_is_replaced(self, mock_projects: Mock) -> None:
        mock_projects.get.side_effect = [Mock(id="org-a-project"), Mock(id="org-b-project")]

        with patch.object(SplunkAOConfig, "_instance", object()):
            resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))
        with patch.object(SplunkAOConfig, "_instance", object()):
            result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert result.project_id == "org-b-project"

    def test_cache_is_dropped_when_config_is_cleared(self, mock_projects: Mock) -> None:
        mock_projects.get.side_effect = [Mock(id="org-a-project"), Mock(id="org-b-project")]

        with patch.object(SplunkAOConfig, "_instance", object()):
            resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))
        # Configuration.reset() leaves the instance as None until the next build.
        with patch.object(SplunkAOConfig, "_instance", None):
            result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert result.project_id == "org-b-project"

    def test_lookup_result_is_dropped_when_config_is_replaced_mid_lookup(self, mock_projects: Mock) -> None:
        org_a = object()

        def replace_config_then_answer(**_: object) -> Mock:
            SplunkAOConfig._instance = object()
            return Mock(id="org-a-project")

        mock_projects.get.side_effect = replace_config_then_answer
        with patch.object(SplunkAOConfig, "_instance", org_a):
            result = resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert result.project_id is None


class TestFailureLogging:
    @pytest.fixture(autouse=True)
    def o11y(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("SPLUNK_AO_O11Y_API_TOKEN", raising=False)
        monkeypatch.setenv("SPLUNK_AO_REALM", "us1")
        monkeypatch.setenv("SPLUNK_AO_O11Y_TOKEN", "ingest-token")
        with patch("splunk_ao.exporter.routing_resolution.resolve_deployment", return_value=DeploymentMode.O11Y):
            yield

    @pytest.fixture
    def mock_logger(self):
        with patch("splunk_ao.exporter.routing_resolution.logger") as mock:
            yield mock

    @pytest.mark.parametrize("api_token, hinted", [(None, True), ("api-token", False)])
    def test_hint_names_the_fix_only_without_api_token(
        self,
        api_token: str | None,
        hinted: bool,
        mock_projects: Mock,
        mock_logger: Mock,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if api_token:
            monkeypatch.setenv("SPLUNK_AO_O11Y_API_TOKEN", api_token)
        mock_projects.get.side_effect = RuntimeError("401")

        resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert ("SPLUNK_AO_O11Y_API_TOKEN" in mock_logger.warning.call_args.args[0]) is hinted

    def test_repeated_failure_warns_once(self, mock_projects: Mock, mock_logger: Mock) -> None:
        mock_projects.get.side_effect = RuntimeError("401")

        resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))
        with _after_failure_ttl():
            resolve_missing_routing_ids(RoutingAttrs(project_name="proj"))

        assert (mock_projects.get.call_count, mock_logger.warning.call_count) == (2, 1)
