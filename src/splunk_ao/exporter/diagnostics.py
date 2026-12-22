"""Diagnostics for successful OTLP responses that reject spans."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import nullcontext, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, cast
from urllib.parse import urlsplit

from google.protobuf.message import DecodeError
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExportResult

from splunk_ao.deployment import DeploymentMode

if TYPE_CHECKING:
    from opentelemetry.exporter.http.transport._base import BaseHTTPResult
    from requests import Response, Session

try:
    from opentelemetry.exporter.http.transport._base import BaseHTTPTransport
    from opentelemetry.exporter.http.transport._requests import RequestsHTTPTransport
except ImportError:
    _OTEL_TRANSPORT_AVAILABLE = False
else:
    _OTEL_TRANSPORT_AVAILABLE = True

_logger = logging.getLogger("splunk_ao.exporter")

ExportFailureCategory = Literal["rejected"]

_MAX_RESPONSE_BYTES = 64 * 1024
_MAX_MESSAGE_LENGTH = 512
_MAX_REJECTION_KEYS = 8
_DEFAULT_LOG_INTERVAL_SECONDS = 60.0
_SAFE_KEY = re.compile(r"[^a-zA-Z0-9_.-]+")
_PROTOBUF_CONTENT_TYPES = frozenset(
    {"application/protobuf", "application/vnd.google.protobuf", "application/x-protobuf"}
)


@dataclass(frozen=True)
class ExportFailure:
    """Sanitized details for the most recent acknowledged rejection."""

    category: ExportFailureCategory
    message: str
    status_code: int
    consecutive_failures: int


@dataclass(frozen=True)
class ExportHealth:
    """Immutable acknowledgement health.

    ``healthy`` is ``None`` before export and after ordinary transport or
    non-2xx failures, ``True`` after an accepted 2xx response, and ``False``
    after a 2xx response that rejects telemetry.
    """

    healthy: bool | None
    consecutive_failures: int
    last_failure: ExportFailure | None


UNKNOWN_EXPORT_HEALTH = ExportHealth(healthy=None, consecutive_failures=0, last_failure=None)


@dataclass(frozen=True)
class _RejectionDetail:
    status_code: int
    detail: str | None = None


@dataclass(frozen=True)
class _ResponseSnapshot:
    status_code: int
    content_type: str = ""
    body: bytes = b""


@dataclass(frozen=True)
class _ExportAttempt:
    result: SpanExportResult
    accepted: bool = False
    rejection: _RejectionDetail | None = None
    redirect_status: int | None = None


class _ExportHealthTracker:
    def __init__(
        self,
        deployment: DeploymentMode,
        endpoint: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        log_interval_seconds: float = _DEFAULT_LOG_INTERVAL_SECONDS,
        logger: logging.Logger = _logger,
    ) -> None:
        self._deployment = deployment
        self._endpoint_host = urlsplit(endpoint).hostname or "configured endpoint"
        self._clock = clock
        self._log_interval_seconds = log_interval_seconds
        self._logger = logger
        self._lock = threading.Lock()
        self._health = UNKNOWN_EXPORT_HEALTH
        self._last_logged_rejection: tuple[int, str | None] | None = None
        self._last_logged_at = 0.0
        self._suppressed_rejections = 0
        self._last_logged_redirect_at: float | None = None

    @property
    def health(self) -> ExportHealth:
        with self._lock:
            return self._health

    def record_rejection(self, detail: _RejectionDetail) -> None:
        message = self._rejection_message(detail)
        now = self._clock()
        log_message: str | None = None
        with self._lock:
            consecutive_failures = self._health.consecutive_failures + 1
            failure = ExportFailure(
                category="rejected",
                message=message,
                status_code=detail.status_code,
                consecutive_failures=consecutive_failures,
            )
            fingerprint = (detail.status_code, detail.detail)
            interval_elapsed = now - self._last_logged_at >= self._log_interval_seconds
            if self._health.healthy is not False or fingerprint != self._last_logged_rejection or interval_elapsed:
                log_message = message
                if self._suppressed_rejections:
                    log_message += f" ({self._suppressed_rejections} repeated rejections suppressed)"
                self._last_logged_rejection = fingerprint
                self._last_logged_at = now
                self._suppressed_rejections = 0
            else:
                self._suppressed_rejections += 1
            self._health = ExportHealth(healthy=False, consecutive_failures=consecutive_failures, last_failure=failure)
        if log_message is not None:
            self._logger.error("%s", log_message)

    def record_success(self) -> None:
        with self._lock:
            should_log_recovery = self._health.healthy is False
            self._health = ExportHealth(healthy=True, consecutive_failures=0, last_failure=None)
            self._last_logged_rejection = None
            self._last_logged_at = 0.0
            self._suppressed_rejections = 0
        if should_log_recovery:
            self._logger.info(
                "Splunk AO OTLP export recovered for %s endpoint %s.", self._deployment.value, self._endpoint_host
            )

    def record_unknown(self, *, redirect_status: int | None = None) -> None:
        """Clear acknowledgement health and rate-limit unfollowed redirect diagnostics."""
        log_redirect = False
        with self._lock:
            self._health = UNKNOWN_EXPORT_HEALTH
            self._last_logged_rejection = None
            self._last_logged_at = 0.0
            self._suppressed_rejections = 0
            if redirect_status is not None:
                now = self._clock()
                last_logged_at = self._last_logged_redirect_at
                if last_logged_at is None or now - last_logged_at >= self._log_interval_seconds:
                    self._last_logged_redirect_at = now
                    log_redirect = True
        if log_redirect:
            self._logger.error(
                "Splunk AO OTLP export to %s endpoint %s returned HTTP %d. "
                "Redirects are disabled. Configure the final OTLP endpoint.",
                self._deployment.value,
                self._endpoint_host,
                redirect_status,
            )

    def _rejection_message(self, rejection: _RejectionDetail) -> str:
        detail = f" {rejection.detail}" if rejection.detail else ""
        return (
            f"Splunk AO OTLP ingest at {self._deployment.value} endpoint "
            f"{self._endpoint_host} returned HTTP {rejection.status_code} but rejected some or all spans."
            f"{detail}"
        )[:_MAX_MESSAGE_LENGTH]


class DiagnosticOTLPSpanExporter(OTLPSpanExporter):
    """OTLP HTTP exporter that detects rejection acknowledgements returned with HTTP 2xx."""

    def __init__(self, *args: Any, deployment: DeploymentMode, **kwargs: Any) -> None:
        configured_endpoint = str(kwargs.get("endpoint", ""))
        super().__init__(*args, **kwargs)
        self._attempt_local = threading.local()
        self._export_lock = threading.Lock() if deployment == DeploymentMode.STANDALONE else nullcontext()
        self._health_tracker = _ExportHealthTracker(deployment, getattr(self, "_endpoint", configured_endpoint))
        # Reuse OTel's transport and its resolved TLS, proxy, and credential configuration.
        client = getattr(self, "_client", None)
        transport = getattr(client, "_transport", None)
        if _OTEL_TRANSPORT_AVAILABLE and client is not None and isinstance(transport, BaseHTTPTransport):
            client._transport = _ResponseCapturingTransport(transport, self._attempt_local)
        else:
            _logger.debug("OTLP HTTP transport unavailable for acknowledgement diagnostics.")

    @property
    def export_health(self) -> ExportHealth:
        return self._health_tracker.health

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        with self._export_lock:
            try:
                attempt = self._export_attempt(spans)
            except Exception:
                self._health_tracker.record_unknown()
                raise
            return self._record_attempt(attempt)

    def _export_batches(self, batches: Iterable[Sequence[ReadableSpan]]) -> SpanExportResult:
        """Export a split standalone batch within one OTLP retry window."""
        with self._export_lock:
            timeout_seconds = self._client._timeout
            deadline = time.monotonic() + timeout_seconds
            failure: _ExportAttempt | None = None
            accepted = True
            try:
                for spans in batches:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        failure = failure or _ExportAttempt(SpanExportResult.FAILURE)
                        break
                    # OTel uses the client's timeout for its internal retry deadline.
                    # Standalone exports share this lock, so the override is scoped to this batch.
                    self._client._timeout = remaining
                    attempt = self._export_attempt(spans)
                    if attempt.result == SpanExportResult.FAILURE:
                        # Prefer the last acknowledged rejection to an unknown transport result.
                        if failure is None or attempt.rejection is not None:
                            failure = attempt
                    else:
                        accepted = accepted and attempt.accepted
            except Exception:
                self._record_attempt(failure or _ExportAttempt(SpanExportResult.FAILURE))
                raise
            finally:
                self._client._timeout = timeout_seconds
            return self._record_attempt(failure or _ExportAttempt(SpanExportResult.SUCCESS, accepted=accepted))

    def _export_attempt(self, spans: Sequence[ReadableSpan]) -> _ExportAttempt:
        self._attempt_local.response = None
        try:
            result = super().export(spans)
            if result != SpanExportResult.SUCCESS:
                return _ExportAttempt(result)

            response = getattr(self._attempt_local, "response", None)
            if response is None:
                return _ExportAttempt(result)
            if 300 <= response.status_code < 400:
                return _ExportAttempt(SpanExportResult.FAILURE, redirect_status=response.status_code)

            rejection = _classify_successful_response(response)
            if rejection is not None:
                return _ExportAttempt(SpanExportResult.FAILURE, rejection=rejection)

            return _ExportAttempt(SpanExportResult.SUCCESS, accepted=True)
        finally:
            self._attempt_local.response = None

    def _record_attempt(self, attempt: _ExportAttempt) -> SpanExportResult:
        if attempt.rejection is not None:
            self._health_tracker.record_rejection(attempt.rejection)
        elif attempt.accepted:
            self._health_tracker.record_success()
        else:
            self._health_tracker.record_unknown(redirect_status=attempt.redirect_status)
        return attempt.result


class _RequestsSessionWithExplicitCA:
    """Keep the original session and set the OTLP trust bundle per request."""

    def __init__(self, session: Session, certificate_file: str) -> None:
        self._session = session
        self._certificate_file = certificate_file

    def request(self, **kwargs: Any) -> Response:
        kwargs.setdefault("verify", self._certificate_file)
        return self._session.request(**kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


if _OTEL_TRANSPORT_AVAILABLE:

    class _ResponseCapturingTransport(BaseHTTPTransport):
        """Observe acknowledgements and redirects from the upstream transport."""

        def __init__(self, transport: BaseHTTPTransport, attempt_local: threading.local) -> None:
            self._transport = transport
            self._attempt_local = attempt_local
            if isinstance(transport, RequestsHTTPTransport):
                session = getattr(transport, "_session", None)
                verify = getattr(session, "verify", None)
                if session is not None and isinstance(verify, str) and verify:
                    # Requests gives the environment CA bundle precedence over Session.verify.
                    transport._session = cast("Session", _RequestsSessionWithExplicitCA(session, verify))

        def request(
            self,
            method: str,
            url: str,
            *,
            headers: dict[str, str] | None = None,
            timeout: float | None = None,
            data: bytes | None = None,
        ) -> BaseHTTPResult:
            self._attempt_local.response = None
            result = self._transport.request(method, url, headers=headers, timeout=timeout, data=data)
            status_code = result.status_code
            if status_code is None:
                return result
            if 300 <= status_code < 400:
                self._attempt_local.response = _ResponseSnapshot(status_code)
            elif 200 <= status_code < 300:
                # Response inspection is best effort for all transport implementations.
                with suppress(Exception):
                    self._attempt_local.response = _snapshot_response(result, status_code)
            return result

        def close(self) -> None:
            self._transport.close()

        def is_connection_error(self, exception: Exception | None) -> bool:
            return self._transport.is_connection_error(exception)


def get_export_health(owner: object) -> ExportHealth:
    """Read acknowledgement health from an SDK exporter ownership surface."""
    health = getattr(owner, "export_health", UNKNOWN_EXPORT_HEALTH)
    return health if isinstance(health, ExportHealth) else UNKNOWN_EXPORT_HEALTH


def _snapshot_response(response: BaseHTTPResult, status_code: int) -> _ResponseSnapshot:
    content_type = next((value for name, value in response.headers().items() if name.lower() == "content-type"), "")
    return _ResponseSnapshot(
        status_code=status_code,
        content_type=content_type.partition(";")[0].strip().lower(),
        body=bytes(response.content()[:_MAX_RESPONSE_BYTES]),
    )


def _classify_successful_response(response: _ResponseSnapshot) -> _RejectionDetail | None:
    if not response.body:
        return None
    if response.content_type == "application/json" or response.content_type.endswith("+json"):
        return _classify_json_acknowledgement(response.body, response.status_code)
    if response.content_type in _PROTOBUF_CONTENT_TYPES:
        return _classify_protobuf_acknowledgement(response.body, response.status_code)
    return None


def _classify_json_acknowledgement(body: bytes, status_code: int) -> _RejectionDetail | None:
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict):
        return None

    partial_success = payload.get("partialSuccess")
    if isinstance(partial_success, dict):
        rejected_spans = _positive_json_integer(partial_success.get("rejectedSpans"))
        if rejected_spans is not None:
            return _RejectionDetail(status_code, f"Rejected spans: {rejected_spans}.")

    invalid = payload.get("invalid")
    if payload.get("valid") != 0 and not invalid:
        return None
    return _RejectionDetail(status_code, _summarize_rejections(invalid))


def _positive_json_integer(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and len(value) <= 19 and value.isdecimal():
        parsed = int(value)
        return parsed if parsed > 0 else None
    return None


def _classify_protobuf_acknowledgement(body: bytes, status_code: int) -> _RejectionDetail | None:
    response = ExportTraceServiceResponse()
    try:
        response.ParseFromString(body)
    except DecodeError:
        return None
    rejected_spans = response.partial_success.rejected_spans
    if rejected_spans <= 0:
        return None
    return _RejectionDetail(status_code, f"Rejected spans: {rejected_spans}.")


def _summarize_rejections(invalid: object) -> str | None:
    if not invalid:
        return None
    if not isinstance(invalid, dict):
        return "The response contained an explicit rejection."

    summaries: list[str] = []
    for key, value in sorted(invalid.items(), key=lambda item: str(item[0]))[:_MAX_REJECTION_KEYS]:
        safe_key = _SAFE_KEY.sub("_", str(key))[:48] or "unknown"
        if isinstance(value, (list, tuple, dict, set)):
            count = len(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            count = max(0, value)
        else:
            count = 1
        summaries.append(f"{safe_key}={count}")
    return f"Rejection categories: {', '.join(summaries)}." if summaries else None
