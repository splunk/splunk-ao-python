"""Opt-in, best-effort name-to-id resolution for OTLP exporter routing.

Runs only when SPLUNK_AO_RESOLVE_ROUTING_IDS is on (also settable as `Configuration.resolve_routing_ids`).
Successes are cached until the SplunkAOConfig instance is replaced or cleared (a name is
only unique within one org); failures are retried after a short TTL. Only one lookup per
destination runs at a time: the caller that starts it waits up to the timeout, and callers
that arrive while it is still running get the names back at once.
"""

from __future__ import annotations

import dataclasses
import os
import threading
import time
from collections.abc import Callable

from splunk_ao.agent_streams import AgentStreams
from splunk_ao.config import SplunkAOConfig
from splunk_ao.deployment import DeploymentMode, O11yConfig, resolve_deployment
from splunk_ao.exporter.config import RoutingAttrs
from splunk_ao.projects import Projects
from splunk_ao.utils.log_config import get_logger

logger = get_logger(__name__)

_FAILURE_CACHE_TTL_SECONDS = 300.0
_LOOKUP_TIMEOUT_SECONDS = 2.0

_NO_API_ACCESS_HINT = (
    " If this is a permission error, the O11y ingest token is being used for the lookup and may lack API"
    " access: set SPLUNK_AO_O11Y_API_TOKEN, or set SPLUNK_AO_PROJECT_ID / SPLUNK_AO_AGENT_STREAM_ID"
    " to skip the lookup."
)

# key -> (resolved id or None, expiry or None for no expiry)
_project_ids: dict[str, tuple[str | None, float | None]] = {}
_agent_stream_ids: dict[str, tuple[str | None, float | None]] = {}
# Warn once per key; a permanent cause would otherwise re-warn every TTL window.
_warned_keys: set[str] = set()
_cache_config: object | None = None

# destination key -> (lookup thread, its result once done)
_in_flight: dict[str, tuple[threading.Thread, list[RoutingAttrs]]] = {}
_in_flight_lock = threading.Lock()


def resolve_missing_routing_ids(routing: RoutingAttrs, timeout: float = _LOOKUP_TIMEOUT_SECONDS) -> RoutingAttrs:
    """Fill in missing project/agent-stream ids from their names. Never raises.

    Returns the routing unchanged when the opt-in is off, when nothing is missing, when
    another caller's lookup for the same destination is still running, or when this
    caller's lookup takes longer than `timeout` seconds.
    """
    # Read the variable directly: a Configuration read would load ./.env into os.environ.
    if os.environ.get("SPLUNK_AO_RESOLVE_ROUTING_IDS", "").lower() not in ("true", "1", "t", "yes"):
        return routing

    project_missing = bool(routing.project_name) and routing.project_id is None
    stream_missing = (
        routing.experiment_id is None and bool(routing.agent_stream_name) and routing.agent_stream_id is None
    )
    if not (project_missing or stream_missing):
        return routing

    key = "\x1f".join(
        str(value)
        for value in (
            routing.project_name,
            routing.project_id,
            routing.agent_stream_name,
            routing.agent_stream_id,
            routing.experiment_id,
        )
    )
    with _in_flight_lock:
        running = _in_flight.get(key)
        if running is not None and running[0].is_alive():
            return routing
        result: list[RoutingAttrs] = []
        worker = threading.Thread(
            target=lambda: result.append(_resolve_missing_ids(routing)), name="splunk-ao-routing-ids", daemon=True
        )
        _in_flight[key] = (worker, result)
        worker.start()

    worker.join(timeout)
    if result:
        return result[0]
    _log_failure(f"timeout\x1f{key}", "Resolving routing ids took longer than %ss; exporting with names only.", timeout)
    return routing


def _resolve_missing_ids(routing: RoutingAttrs) -> RoutingAttrs:
    _drop_caches_if_config_replaced()

    project_name = routing.project_name
    project_id = routing.project_id
    if project_name and project_id is None:
        project_id = _cached_resolve(_project_ids, project_name, lambda: _resolve_project_id(project_name))

    stream_name = routing.agent_stream_name
    agent_stream_id = routing.agent_stream_id
    stream_project_id = project_id
    # Experiment routing excludes agent-stream routing (see resolve_routing).
    if routing.experiment_id is None and stream_name and agent_stream_id is None and stream_project_id:
        agent_stream_id = _cached_resolve(
            _agent_stream_ids,
            f"{stream_project_id}\x1f{stream_name}",
            lambda: _resolve_agent_stream_id(stream_name, stream_project_id),
        )

    if project_id == routing.project_id and agent_stream_id == routing.agent_stream_id:
        return routing
    return dataclasses.replace(routing, project_id=project_id, agent_stream_id=agent_stream_id)


def _drop_caches_if_config_replaced() -> None:
    global _cache_config
    current = SplunkAOConfig._instance
    if current is _cache_config:
        return
    # Replaced or cleared (reset() sets None); a first build (None -> instance) keeps what's cached.
    if _cache_config is not None:
        _reset_caches()
    _cache_config = current


def _cached_resolve(
    cache: dict[str, tuple[str | None, float | None]], key: str, resolve: Callable[[], str | None]
) -> str | None:
    entry = cache.get(key)
    if entry is not None and (entry[1] is None or entry[1] > time.monotonic()):
        return entry[0]
    owner = SplunkAOConfig._instance
    value = resolve()
    if owner is not None and SplunkAOConfig._instance is not owner:
        # The config was replaced mid-lookup, so the result may belong to the previous org.
        return None
    cache[key] = (value, None if value is not None else time.monotonic() + _FAILURE_CACHE_TTL_SECONDS)
    _drop_caches_if_config_replaced()
    return value


def _log_failure(key: str, message: str, *args: object, exc_info: bool = False) -> None:
    if key in _warned_keys:
        logger.debug(message, *args, exc_info=exc_info)
        return
    _warned_keys.add(key)
    logger.warning(message, *args, exc_info=exc_info)


def _missing_api_token_hint() -> str:
    try:
        missing = resolve_deployment() == DeploymentMode.O11Y and O11yConfig.from_env().o11y_api_token is None
    except Exception:
        return ""
    return _NO_API_ACCESS_HINT if missing else ""


def _resolve_project_id(project_name: str) -> str | None:
    try:
        project = Projects().get(name=project_name)
    except Exception:
        _log_failure(
            project_name,
            "Could not resolve project id for project %r; exporting with the project name only."
            + _missing_api_token_hint(),
            project_name,
            exc_info=True,
        )
        return None
    if project is None:
        _log_failure(project_name, "Could not resolve project id for project %r: no such project.", project_name)
        return None
    return project.id


def _resolve_agent_stream_id(agent_stream_name: str, project_id: str) -> str | None:
    key = f"{project_id}\x1f{agent_stream_name}"
    try:
        agent_stream = AgentStreams().get(name=agent_stream_name, project_id=project_id)
    except Exception:
        _log_failure(
            key,
            "Could not resolve agent stream id for agent stream %r; exporting with the agent stream name only.",
            agent_stream_name,
            exc_info=True,
        )
        return None
    if agent_stream is None:
        _log_failure(
            key, "Could not resolve agent stream id for agent stream %r: no such agent stream.", agent_stream_name
        )
        return None
    return agent_stream.id


def _reset_caches() -> None:
    _project_ids.clear()
    _agent_stream_ids.clear()
    _warned_keys.clear()


def _reset_caches_for_tests() -> None:
    global _cache_config
    _reset_caches()
    _cache_config = None
    with _in_flight_lock:
        _in_flight.clear()


__all__ = ["resolve_missing_routing_ids"]
