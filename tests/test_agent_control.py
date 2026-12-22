import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest

from splunk_ao import AgentControlTarget, AgentControlTargetUnresolvedError, get_agent_control_target, simulations
from splunk_ao.constants import DEFAULT_AGENT_STREAM_NAME, DEFAULT_PROJECT_NAME
from splunk_ao.decorator import splunk_ao_context
from splunk_ao.logger.control import ControlAppliesTo
from splunk_ao.utils.singleton import SplunkAOLoggerSingleton


@pytest.fixture(autouse=True)
def reset_agent_control_helper_state(monkeypatch):
    # Given: no log stream ID environment override or cached logger state
    monkeypatch.delenv("SPLUNK_AO_PROJECT", raising=False)
    monkeypatch.delenv("SPLUNK_AO_AGENT_STREAM", raising=False)
    monkeypatch.delenv("SPLUNK_AO_LOG_STREAM", raising=False)
    monkeypatch.delenv("SPLUNK_AO_AGENT_STREAM_ID", raising=False)
    monkeypatch.delenv("SPLUNK_AO_LOG_STREAM_ID", raising=False)
    monkeypatch.delenv("SPLUNK_AO_PROJECT_ID", raising=False)
    SplunkAOLoggerSingleton().reset_all()
    monkeypatch.setattr(SplunkAOLoggerSingleton, "get_all_loggers", lambda self: {})
    monkeypatch.setattr(
        splunk_ao_context, "get_logger_instance", lambda *args, **kwargs: SimpleNamespace(flush=lambda: None)
    )
    splunk_ao_context.reset()

    yield

    # Then: context and singleton state are restored for following tests
    splunk_ao_context.reset()
    SplunkAOLoggerSingleton().reset_all()


def _stub_cached_logger(monkeypatch, logger: SimpleNamespace) -> None:
    key = (threading.current_thread().name, "batch", logger.project_name, logger.agent_stream_name)
    monkeypatch.setattr(SplunkAOLoggerSingleton, "get_all_loggers", lambda self: {key: logger})


def _stub_cached_loggers(monkeypatch, loggers: dict[tuple[str, ...], SimpleNamespace]) -> None:
    monkeypatch.setattr(SplunkAOLoggerSingleton, "get_all_loggers", lambda self: loggers)


def test_control_applies_to_supports_agent_control_values() -> None:
    # Given: the supported Agent Control parent execution types
    applies_to = {value.value for value in ControlAppliesTo}

    # Then: the SDK preserves all values without adding unsupported types
    assert applies_to == {"llm_call", "tool_call", "retriever_call", "trace_call", "session_call"}


def test_get_agent_control_target_uses_explicit_log_stream_id() -> None:
    # Given: an explicit Galileo log stream ID
    agent_stream_id = str(uuid4())

    # When: resolving an Agent Control target
    target = get_agent_control_target(agent_stream_id=agent_stream_id)

    # Then: the target is log-stream scoped
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id)


def test_get_agent_control_target_uses_env_project_id_with_explicit_log_stream_id(monkeypatch) -> None:
    # Given: an explicit Galileo log stream ID and project ID from the environment
    agent_stream_id = str(uuid4())
    project_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", project_id)

    # When: resolving an Agent Control target
    target = get_agent_control_target(agent_stream_id=agent_stream_id)

    # Then: the helper includes the informational project ID consistently
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_uses_explicit_future_target() -> None:
    # Given: an explicit non-log-stream Agent Control target
    project_id = str(uuid4())

    # When: resolving the target
    target = get_agent_control_target(target_type="agent", target_id="agent-123", project_id=project_id)

    # Then: the helper packages the target without Galileo log-stream validation
    assert target == AgentControlTarget(target_type="agent", target_id="agent-123", project_id=project_id)


def test_get_agent_control_target_uses_env_log_stream_id(monkeypatch) -> None:
    # Given: a Galileo log stream ID in the environment
    agent_stream_id = str(uuid4())
    project_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM_ID", agent_stream_id)
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", project_id)

    # When: resolving an Agent Control target
    target = get_agent_control_target()

    # Then: the target uses the env-provided IDs
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_prefers_scoped_ids_and_restores_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: stream and project IDs in the environment and in the scope
    env_stream_id, env_project_id = str(uuid4()), str(uuid4())
    context_stream_id, context_project_id = str(uuid4()), str(uuid4())
    explicit_project_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM_ID", env_stream_id)
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", env_project_id)

    # When: resolving inside and outside the scope
    with splunk_ao_context(agent_stream_id=context_stream_id, project_id=context_project_id):
        scoped_target = get_agent_control_target()
        target_with_audit_override = get_agent_control_target(project_id=explicit_project_id)
    environment_target = get_agent_control_target()

    # Then: scoped IDs replace environment IDs until the scope exits
    assert scoped_target == AgentControlTarget("log_stream", context_stream_id, context_project_id)
    assert target_with_audit_override == AgentControlTarget("log_stream", context_stream_id, explicit_project_id)
    assert environment_target == AgentControlTarget("log_stream", env_stream_id, env_project_id)


@pytest.mark.parametrize("project_name", (None, "scope-project"))
def test_get_agent_control_target_uses_env_project_id_only_without_a_scoped_project(
    monkeypatch: pytest.MonkeyPatch, project_name: str | None
) -> None:
    # Given: the default audit project ID and a scoped stream ID
    env_project_id, context_stream_id = str(uuid4()), str(uuid4())
    explicit_project_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", env_project_id)

    # When: resolving the stream with and without an explicit audit project ID
    with splunk_ao_context(project=project_name, agent_stream_id=context_stream_id):
        target = get_agent_control_target()
        target_with_audit_override = get_agent_control_target(project_id=explicit_project_id)

    # Then: a scoped project name prevents use of the default audit project ID
    expected_project_id = env_project_id if project_name is None else None
    assert target == AgentControlTarget("log_stream", context_stream_id, expected_project_id)
    assert target_with_audit_override == AgentControlTarget("log_stream", context_stream_id, explicit_project_id)


def test_get_agent_control_target_rejects_invalid_scoped_stream_id() -> None:
    # Given: a configured stream ID that is not a UUID
    with splunk_ao_context(agent_stream_id="prod"):
        # When and then: resolving reports the invalid scope instead of falling back
        with pytest.raises(AgentControlTargetUnresolvedError, match=r"splunk_ao_context\(agent_stream_id\)"):
            get_agent_control_target()


@pytest.fixture
def a_simulation_session() -> simulations.SimulationSession:
    return simulations.SimulationSession(
        project_id=uuid4(),
        project_name="simulation-project",
        scenario_id=uuid4(),
        scenario_name="scenario",
        simulation_run_id=uuid4(),
        simulation_session_id=uuid4(),
        agent_stream_id=uuid4(),
        agent_stream_name="scenario-stream",
    )


def test_get_agent_control_target_uses_simulation_project_for_implicit_stream(
    a_simulation_session: simulations.SimulationSession,
) -> None:
    # Given: a simulation session and a caller-supplied project ID from another project
    explicit_project_id = str(uuid4())

    # When: resolving the session's stream without a target override
    with simulations.session_context(a_simulation_session):
        target = get_agent_control_target(project_id=explicit_project_id)

    # Then: the audit project belongs to the resolved stream
    assert target == AgentControlTarget(
        target_type="log_stream",
        target_id=str(a_simulation_session.agent_stream_id),
        project_id=str(a_simulation_session.project_id),
    )


@pytest.mark.parametrize("env_key", ("SPLUNK_AO_AGENT_STREAM_ID", "SPLUNK_AO_LOG_STREAM_ID"))
def test_get_agent_control_target_prefers_active_simulation_over_environment(
    monkeypatch: pytest.MonkeyPatch, a_simulation_session: simulations.SimulationSession, env_key: str
) -> None:
    # Given: an environment default that points to a different project and stream
    env_stream_id = str(uuid4())
    env_project_id = str(uuid4())
    monkeypatch.setenv(env_key, env_stream_id)
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", env_project_id)

    # When: resolving the target inside the simulation and again after it exits
    with simulations.session_context(a_simulation_session):
        simulation_target = get_agent_control_target()
    environment_target = get_agent_control_target()

    # Then: the session supplies both IDs while it is active
    assert simulation_target == AgentControlTarget(
        target_type="log_stream",
        target_id=str(a_simulation_session.agent_stream_id),
        project_id=str(a_simulation_session.project_id),
    )
    assert environment_target == AgentControlTarget(
        target_type="log_stream", target_id=env_stream_id, project_id=env_project_id
    )


def test_get_agent_control_target_strips_env_ids(monkeypatch) -> None:
    # Given: Galileo ID environment values with accidental surrounding whitespace
    agent_stream_id = str(uuid4())
    project_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM_ID", f"  {agent_stream_id}  ")
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", f"  {project_id}  ")

    # When: resolving an Agent Control target
    target = get_agent_control_target()

    # Then: the returned IDs are normalized before validation and use
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_strips_explicit_log_stream_target_id() -> None:
    # Given: an explicit Galileo log stream target ID with accidental whitespace
    agent_stream_id = str(uuid4())

    # When: resolving an Agent Control target
    target = get_agent_control_target(target_id=f"  {agent_stream_id}  ")

    # Then: the explicit target ID is normalized before validation and use
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id)


def test_get_agent_control_target_uses_cached_context_logger(monkeypatch) -> None:
    # Given: an active Galileo context with an already-resolved logger
    project_id = str(uuid4())
    agent_stream_id = str(uuid4())
    logger = SimpleNamespace(
        project_name="project-a",
        agent_stream_name="stream-a",
        project_id=project_id,
        agent_stream_id=agent_stream_id,
        terminate=lambda: None,
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving an Agent Control target
    with splunk_ao_context(project="project-a", agent_stream="stream-a"):
        target = get_agent_control_target()

    # Then: the helper reads the resolved IDs without creating a new logger
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_matches_cached_logger_by_scoped_project_id(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: a cached logger with a stream name and a resolved project ID
    logger = SimpleNamespace(
        project_name="project-a", agent_stream_name="stream-a", project_id=str(uuid4()), agent_stream_id=str(uuid4())
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving a named stream with the project selected by ID
    with splunk_ao_context(project_id=logger.project_id, agent_stream=logger.agent_stream_name):
        target = get_agent_control_target()

    # Then: the cached logger supplies the selected stream ID
    assert target == AgentControlTarget("log_stream", logger.agent_stream_id, logger.project_id)


def test_get_agent_control_target_uses_cached_default_logger(monkeypatch) -> None:
    # Given: Galileo initialized a logger with default project and log-stream names
    project_id = str(uuid4())
    agent_stream_id = str(uuid4())
    logger = SimpleNamespace(
        project_name=DEFAULT_PROJECT_NAME,
        agent_stream_name=DEFAULT_AGENT_STREAM_NAME,
        project_id=project_id,
        agent_stream_id=agent_stream_id,
        terminate=lambda: None,
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving an Agent Control target without explicit context names
    target = get_agent_control_target()

    # Then: the helper reuses the default logger's resolved log-stream ID
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_uses_cached_env_default_logger(monkeypatch) -> None:
    # Given: Galileo initialized a logger using environment-provided default names
    project_id = str(uuid4())
    agent_stream_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_PROJECT", "project-env")
    monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM", "stream-env")
    logger = SimpleNamespace(
        project_name="project-env",
        agent_stream_name="stream-env",
        project_id=project_id,
        agent_stream_id=agent_stream_id,
        terminate=lambda: None,
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving an Agent Control target without explicit context names
    target = get_agent_control_target()

    # Then: the helper follows Galileo's env fallback and reuses the resolved ID
    assert target == AgentControlTarget(target_type="log_stream", target_id=agent_stream_id, project_id=project_id)


def test_get_agent_control_target_ignores_cached_logger_from_other_thread(monkeypatch) -> None:
    # Given: a cached logger for the same default target but from another thread
    logger = SimpleNamespace(
        project_name=DEFAULT_PROJECT_NAME,
        agent_stream_name=DEFAULT_AGENT_STREAM_NAME,
        project_id=str(uuid4()),
        agent_stream_id=str(uuid4()),
        terminate=lambda: None,
    )
    _stub_cached_loggers(
        monkeypatch, {("other-thread", "batch", DEFAULT_PROJECT_NAME, DEFAULT_AGENT_STREAM_NAME): logger}
    )

    # When/Then: resolving the target does not use another thread's logger
    with pytest.raises(AgentControlTargetUnresolvedError, match="Could not resolve Splunk AO agent stream ID"):
        get_agent_control_target()


def test_get_agent_control_target_prefers_cached_logger_project_id_over_env(monkeypatch) -> None:
    # Given: env project ID is stale but the cached logger has the resolved project ID
    cached_project_id = str(uuid4())
    env_project_id = str(uuid4())
    agent_stream_id = str(uuid4())
    monkeypatch.setenv("SPLUNK_AO_PROJECT_ID", env_project_id)
    logger = SimpleNamespace(
        project_name=DEFAULT_PROJECT_NAME,
        agent_stream_name=DEFAULT_AGENT_STREAM_NAME,
        project_id=cached_project_id,
        agent_stream_id=agent_stream_id,
        terminate=lambda: None,
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving from cached logger state
    target = get_agent_control_target()

    # Then: the informational project ID matches the resolved log stream
    assert target == AgentControlTarget(
        target_type="log_stream", target_id=agent_stream_id, project_id=cached_project_id
    )


def test_get_agent_control_target_uses_explicit_project_id_with_cached_logger(monkeypatch) -> None:
    # Given: a caller explicitly overrides the informational project ID
    cached_project_id = str(uuid4())
    explicit_project_id = str(uuid4())
    agent_stream_id = str(uuid4())
    logger = SimpleNamespace(
        project_name=DEFAULT_PROJECT_NAME,
        agent_stream_name=DEFAULT_AGENT_STREAM_NAME,
        project_id=cached_project_id,
        agent_stream_id=agent_stream_id,
        terminate=lambda: None,
    )
    _stub_cached_logger(monkeypatch, logger)

    # When: resolving from cached logger state with an explicit project ID
    target = get_agent_control_target(project_id=explicit_project_id)

    # Then: explicit input wins over the cached informational project ID
    assert target == AgentControlTarget(
        target_type="log_stream", target_id=agent_stream_id, project_id=explicit_project_id
    )


def test_get_agent_control_target_rejects_invalid_log_stream_id(monkeypatch) -> None:
    # Given: an invalid Galileo log stream ID in the environment
    monkeypatch.setenv("SPLUNK_AO_AGENT_STREAM_ID", "prod")

    # When/Then: resolving the target fails before sending a malformed target to Agent Control
    with pytest.raises(AgentControlTargetUnresolvedError, match="SPLUNK_AO_AGENT_STREAM_ID='prod' is not a valid UUID"):
        get_agent_control_target()


def test_get_agent_control_target_rejects_invalid_explicit_log_stream_id() -> None:
    # Given: an invalid explicit Galileo log stream ID

    # When/Then: resolving the target fails before sending a malformed target to Agent Control
    with pytest.raises(AgentControlTargetUnresolvedError, match="agent_stream_id='prod' is not a valid UUID"):
        get_agent_control_target(agent_stream_id="prod")


def test_get_agent_control_target_rejects_invalid_explicit_log_stream_target_id() -> None:
    # Given: an invalid explicit target ID for the default log-stream target type

    # When/Then: resolving the target fails before sending a malformed target to Agent Control
    with pytest.raises(AgentControlTargetUnresolvedError, match="target_id='prod' is not a valid UUID"):
        get_agent_control_target(target_id="prod")


def test_get_agent_control_target_rejects_missing_future_target_id() -> None:
    # Given: a non-log-stream target type without an explicit target ID

    # When/Then: resolving the target fails with an actionable error
    with pytest.raises(AgentControlTargetUnresolvedError, match="Provide target_id=<id> explicitly"):
        get_agent_control_target(target_type="agent")


def test_get_agent_control_target_rejects_conflicting_ids() -> None:
    # Given: conflicting target ID inputs

    # When/Then: resolving the target fails before choosing one arbitrarily
    with pytest.raises(AgentControlTargetUnresolvedError, match="target_id and agent_stream_id must match"):
        get_agent_control_target(target_id=str(uuid4()), agent_stream_id=str(uuid4()))


def test_get_agent_control_target_errors_when_unresolved() -> None:
    # Given: no explicit ID, env ID, or cached context logger

    # When/Then: resolving the target fails with the supported resolution options
    with pytest.raises(AgentControlTargetUnresolvedError, match="Could not resolve Splunk AO agent stream ID"):
        get_agent_control_target()
