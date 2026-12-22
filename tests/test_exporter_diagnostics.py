"""Tests for successful-response OTLP rejection diagnostics."""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import FrozenInstanceError
from importlib.util import module_from_spec, spec_from_file_location
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from opentelemetry.exporter.http.transport._base import BaseHTTPResult, BaseHTTPTransport
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor, SpanExportResult
from requests import Response, Session
from requests.adapters import HTTPAdapter
from requests.exceptions import ContentDecodingError, Timeout

from splunk_ao.deployment import DeploymentMode
from splunk_ao.exporter import diagnostics
from splunk_ao.exporter.diagnostics import (
    UNKNOWN_EXPORT_HEALTH,
    DiagnosticOTLPSpanExporter,
    ExportHealth,
    _ExportHealthTracker,
    _RejectionDetail,
)
from splunk_ao.exporter.sink import BatchConfig, build_span_sink
from splunk_ao.exporter.span_transform import NormalizingSpanExporter
from splunk_ao.logger.logger import SplunkAOLogger
from splunk_ao.otel import SplunkAOSpanProcessor


class FakeSession:
    def __init__(self, *responses: Response | Exception) -> None:
        self.headers: dict[str, str] = {}
        self.responses = list(responses)
        self.post_calls = 0

    def request(self, **_: Any) -> Response:
        outcome = self.responses[min(self.post_calls, len(self.responses) - 1)]
        self.post_calls += 1
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def close(self) -> None:
        pass


def response(status_code: int = 200, body: bytes = b"", content_type: str = "application/json") -> Response:
    result = Response()
    result.status_code = status_code
    result._content = body
    result.headers["Content-Type"] = content_type
    result.reason = "test response"
    return result


def diagnostic_exporter(session: FakeSession) -> DiagnosticOTLPSpanExporter:
    return DiagnosticOTLPSpanExporter(
        endpoint="https://ingest.example.test/v2/trace/otlp",
        headers={"X-SF-Token": "placeholder-secret"},
        session=session,
        deployment=DeploymentMode.O11Y,
        timeout=0.01,
    )


def test_splunk_json_rejection_returns_failure_without_retry_or_sensitive_logging() -> None:
    session = FakeSession(
        response(
            body=(
                b'{"valid":0,"invalid":{"nilServiceName":["private payload"],"bad.attribute":{"nested":"not logged"}}}'
            )
        )
    )
    exporter = diagnostic_exporter(session)
    logger = MagicMock()
    exporter._health_tracker._logger = logger

    result = exporter.export(())

    assert result == SpanExportResult.FAILURE
    assert session.post_calls == 1
    assert exporter.export_health.last_failure is not None
    assert exporter.export_health.last_failure.category == "rejected"
    log_message = logger.error.call_args.args[1]
    assert "nilServiceName=1" in log_message
    assert "bad.attribute=1" in log_message
    assert "private payload" not in log_message
    assert "not logged" not in log_message
    assert exporter._attempt_local.response is None


def test_positive_otlp_partial_success_returns_failure_without_retry() -> None:
    acknowledgement = ExportTraceServiceResponse()
    acknowledgement.partial_success.rejected_spans = 3
    acknowledgement.partial_success.error_message = "do not retain this backend detail"
    session = FakeSession(response(body=acknowledgement.SerializeToString(), content_type="application/x-protobuf"))
    exporter = diagnostic_exporter(session)

    result = exporter.export(())

    assert result == SpanExportResult.FAILURE
    assert session.post_calls == 1
    assert exporter.export_health.last_failure is not None
    assert "Rejected spans: 3" in exporter.export_health.last_failure.message
    assert "backend detail" not in exporter.export_health.last_failure.message
    assert exporter._attempt_local.response is None


@pytest.mark.parametrize("rejected_spans", [3, "3"])
def test_positive_json_otlp_partial_success_returns_failure_without_backend_detail(rejected_spans: int | str) -> None:
    body = json.dumps(
        {"partialSuccess": {"rejectedSpans": rejected_spans, "errorMessage": "do not retain this backend detail"}}
    ).encode()
    exporter = diagnostic_exporter(FakeSession(response(body=body)))

    assert exporter.export(()) == SpanExportResult.FAILURE
    assert exporter.export_health.last_failure is not None
    assert "Rejected spans: 3" in exporter.export_health.last_failure.message
    assert "backend detail" not in exporter.export_health.last_failure.message


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (b"", "application/x-protobuf"),
        (b'{"valid":1}', "application/json"),
        (b'{"other":"value"}', "application/json"),
        (b'{"partialSuccess":{"rejectedSpans":"0","errorMessage":"advisory"}}', "application/json"),
        (b'{"partialSuccess":{"rejectedSpans":"invalid"}}', "application/json"),
        (b"not-json", "application/json"),
        (b"\x80", "application/x-protobuf"),
    ],
)
def test_successful_or_unrecognized_acknowledgements_remain_successful(body: bytes, content_type: str) -> None:
    exporter = diagnostic_exporter(FakeSession(response(body=body, content_type=content_type)))

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health == ExportHealth(healthy=True, consecutive_failures=0, last_failure=None)
    assert exporter._attempt_local.response is None


def test_zero_rejected_spans_with_advisory_message_is_successful() -> None:
    acknowledgement = ExportTraceServiceResponse()
    acknowledgement.partial_success.error_message = "advisory only"
    exporter = diagnostic_exporter(
        FakeSession(response(body=acknowledgement.SerializeToString(), content_type="application/protobuf"))
    )

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health.healthy is True


def test_ordinary_http_failure_is_left_to_the_standard_exporter() -> None:
    exporter = diagnostic_exporter(FakeSession(response(body=b'{"valid":1}'), response(401)))
    logger = MagicMock()
    exporter._health_tracker._logger = logger

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health.healthy is True
    assert exporter.export(()) == SpanExportResult.FAILURE
    assert exporter.export_health.healthy is None
    logger.error.assert_not_called()
    assert exporter._attempt_local.response is None


@pytest.mark.parametrize(
    ("certificate_file", "traces_certificate", "generic_certificate", "ambient_setting", "expected_verify"),
    [
        ("argument.pem", "traces.pem", "generic.pem", "REQUESTS_CA_BUNDLE", "argument.pem"),
        (None, "traces.pem", "generic.pem", "REQUESTS_CA_BUNDLE", "traces.pem"),
        (None, "", "generic.pem", "CURL_CA_BUNDLE", "generic.pem"),
        (None, "", "", "REQUESTS_CA_BUNDLE", "ambient.pem"),
        (None, "", "", None, True),
    ],
)
def test_otlp_ca_precedence_preserves_tls_and_proxy_settings(
    monkeypatch: pytest.MonkeyPatch,
    certificate_file: str | None,
    traces_certificate: str,
    generic_certificate: str,
    ambient_setting: str | None,
    expected_verify: str | bool,
) -> None:
    # Given: distinct CA settings and a caller-provided Requests session.
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_CERTIFICATE", traces_certificate)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_CERTIFICATE", generic_certificate)
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    if ambient_setting:
        monkeypatch.setenv(ambient_setting, "ambient.pem")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.test:8080")
    monkeypatch.setenv("https_proxy", "http://proxy.example.test:8080")
    monkeypatch.setenv("no_proxy", "localhost")
    endpoint = "https://ingest.example.test/otel/v1/traces"
    with Session() as session, patch.object(HTTPAdapter, "send", return_value=response()) as send:
        exporter = DiagnosticOTLPSpanExporter(
            endpoint=endpoint,
            session=session,
            certificate_file=certificate_file,
            client_certificate_file="client.pem",
            client_key_file="client-key.pem",
            deployment=DeploymentMode.STANDALONE,
        )

        # When: the upstream Requests transport sends the batch.
        assert exporter.export(()) == SpanExportResult.SUCCESS

        # Then: the request retains mTLS and proxy handling alongside the expected trust bundle.
        options = send.call_args.kwargs
        assert options["verify"] == expected_verify
        assert options["cert"] == ("client.pem", "client-key.pem")
        assert options["proxies"]["https"] == "http://proxy.example.test:8080"


@pytest.mark.parametrize("status_code", [307, 308])
def test_otlp_redirect_fails_without_following_or_logging_response_details(status_code: int) -> None:
    redirect = response(status_code, body=b"private response")
    redirect.headers["Location"] = "https://other.example.test/secret-path"
    redirect.reason = "private status detail"
    session = FakeSession(response(), redirect)
    exporter = diagnostic_exporter(session)
    clock = MagicMock(return_value=10.0)
    logger = MagicMock()
    exporter._health_tracker._logger = logger
    exporter._health_tracker._clock = clock

    with patch.object(session, "request", wraps=session.request) as request:
        assert exporter.export(()) == SpanExportResult.SUCCESS
        assert exporter.export(()) == SpanExportResult.FAILURE
        assert exporter.export(()) == SpanExportResult.FAILURE
        assert request.call_count == 3
        assert all(call.kwargs["allow_redirects"] is False for call in request.call_args_list)

    assert exporter.export_health.healthy is None
    logger.error.assert_called_once()
    assert f"HTTP {status_code}" in logger.error.call_args.args[0] % logger.error.call_args.args[1:]
    assert "private" not in str(logger.error.call_args)
    assert "secret-path" not in str(logger.error.call_args)
    assert exporter._attempt_local.response is None

    clock.return_value = 71.0
    assert exporter.export(()) == SpanExportResult.FAILURE
    assert logger.error.call_count == 2


def test_transport_exception_is_unchanged_and_clears_response_snapshot() -> None:
    exporter = diagnostic_exporter(FakeSession(Timeout("standard exporter failure")))
    exporter._attempt_local.response = object()

    assert exporter.export(()) == SpanExportResult.FAILURE

    assert exporter.export_health.healthy is None
    assert exporter._attempt_local.response is None


@pytest.mark.parametrize("unreadable_method", ["headers", "content"])
def test_unreadable_otlp_response_keeps_upstream_success(unreadable_method: str) -> None:
    result = MagicMock(spec=BaseHTTPResult, status_code=200, reason="OK", error=None)
    result.headers.return_value = {"content-type": "application/json"}
    result.content.return_value = b'{"valid":1}'
    getattr(result, unreadable_method).side_effect = ContentDecodingError("test acknowledgement decode failure")
    transport = MagicMock(spec=BaseHTTPTransport)
    transport.request.return_value = result
    exporter = DiagnosticOTLPSpanExporter(deployment=DeploymentMode.STANDALONE, _transport=transport)

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health == UNKNOWN_EXPORT_HEALTH
    getattr(result, unreadable_method).assert_called_once()
    transport.request.assert_called_once()


def test_unrecognized_otlp_transport_keeps_upstream_success() -> None:
    transport = MagicMock()
    transport.request.return_value = SimpleNamespace(status_code=200, reason="OK", error=None)
    exporter = DiagnosticOTLPSpanExporter(deployment=DeploymentMode.STANDALONE, _transport=transport)

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health == UNKNOWN_EXPORT_HEALTH
    transport.request.assert_called_once()


@pytest.mark.parametrize("missing_module", ["_base", "_requests"])
def test_unavailable_private_otlp_import_keeps_exporter_usable(
    monkeypatch: pytest.MonkeyPatch, missing_module: str
) -> None:
    # Reload the SDK module in isolation. The public upstream exporter is already available.
    name = "test_diagnostics_without_private_otlp_transport"
    spec = spec_from_file_location(name, diagnostics.__file__)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    with monkeypatch.context() as imports:
        imports.setitem(sys.modules, f"opentelemetry.exporter.http.transport.{missing_module}", None)
        spec.loader.exec_module(module)

    session = FakeSession(response(body=b'{"valid":0}'))
    exporter = module.DiagnosticOTLPSpanExporter(deployment=DeploymentMode.STANDALONE, session=session)

    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health.healthy is None
    assert session.post_calls == 1


def test_repeated_rejections_are_rate_limited_and_recovery_logs_once() -> None:
    clock = MagicMock(return_value=10.0)
    logger = MagicMock()
    tracker = _ExportHealthTracker(
        DeploymentMode.O11Y, "https://ingest.example.test/v2/trace/otlp", clock=clock, logger=logger
    )

    rejection = _RejectionDetail(200, "Rejection categories: nilServiceName=1.")
    tracker.record_rejection(rejection)
    tracker.record_rejection(rejection)
    assert logger.error.call_count == 1

    clock.return_value = 71.0
    tracker.record_rejection(rejection)
    assert logger.error.call_count == 2
    assert "1 repeated rejections suppressed" in logger.error.call_args.args[1]

    tracker.record_success()
    tracker.record_success()
    assert logger.info.call_count == 1
    assert tracker.health == ExportHealth(healthy=True, consecutive_failures=0, last_failure=None)


def test_split_batch_logs_recovery_only_after_a_fully_accepted_export() -> None:
    # Given: a split batch whose first acknowledgement rejects a span.
    session = FakeSession(response(body=b'{"partialSuccess":{"rejectedSpans":1}}'), response(), response())
    exporter = DiagnosticOTLPSpanExporter(deployment=DeploymentMode.STANDALONE, session=session)
    logger = MagicMock()
    exporter._health_tracker._logger = logger

    # When: a later request from the same batch succeeds.
    assert exporter._export_batches(((), ())) == SpanExportResult.FAILURE

    # Then: the batch still shows the rejection, and only the next accepted export logs recovery.
    assert session.post_calls == 2
    assert exporter.export_health.healthy is False
    assert logger.error.call_count == 1
    logger.info.assert_not_called()
    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert exporter.export_health.healthy is True
    logger.info.assert_called_once()


def test_split_batch_uses_remaining_retry_timeout_and_restores_it(monkeypatch: pytest.MonkeyPatch) -> None:
    # Given: the first request uses most of the configured timeout.
    server_busy = response(429)
    server_busy.headers["Retry-After"] = "2"
    session = FakeSession(response(), server_busy, response())
    clock = iter((10.0, 10.0, 14.0, 15.0))
    monkeypatch.setattr(diagnostics, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    request = MagicMock(wraps=session.request)
    monkeypatch.setattr(session, "request", request)
    exporter = DiagnosticOTLPSpanExporter(deployment=DeploymentMode.STANDALONE, session=session, timeout=5.0)

    # When: the second request asks to retry beyond the remaining budget.
    assert exporter._export_batches(((), (), ())) == SpanExportResult.FAILURE

    # Then: it does not retry or start the third request. Ordinary export gets the configured timeout again.
    assert request.call_count == 2
    assert request.call_args_list[0].kwargs["timeout"] == pytest.approx(5.0, abs=0.05)
    assert request.call_args_list[1].kwargs["timeout"] == pytest.approx(1.0, abs=0.05)
    assert exporter.export(()) == SpanExportResult.SUCCESS
    assert request.call_args.kwargs["timeout"] == pytest.approx(5.0, abs=0.05)


def test_export_health_snapshots_are_immutable_and_thread_safe() -> None:
    tracker = _ExportHealthTracker(DeploymentMode.O11Y, "https://ingest.example.test/v2/trace/otlp", logger=MagicMock())
    rejection = _RejectionDetail(200)

    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda _: tracker.record_rejection(rejection), range(100)))

    health = tracker.health
    assert health.consecutive_failures == 100
    assert health.last_failure is not None
    assert health.last_failure.consecutive_failures == 100
    with pytest.raises(FrozenInstanceError):
        health.consecutive_failures = 0


def test_logger_path_reports_rejection_without_failing_the_logged_operation() -> None:
    exporter = diagnostic_exporter(FakeSession(response(body=b'{"valid":0}')))
    sink = build_span_sink(exporter, BatchConfig(schedule_delay_millis=60_000))
    logger = SplunkAOLogger(project_id="project-id", agent_stream_id="stream-id", _sink=sink)
    try:
        logger.add_single_llm_span_trace(input="question", output="answer", model="test-model")

        assert logger.flush() is None
        assert sink.export_health.healthy is False
        assert logger.export_health == sink.export_health
    finally:
        sink.shutdown()


def test_user_wired_processor_reports_rejection_without_failing_span_completion() -> None:
    exporter = diagnostic_exporter(FakeSession(response(body=b'{"valid":0}')))
    normalizing_exporter = NormalizingSpanExporter(exporter, Resource.create())
    processor = SplunkAOSpanProcessor(SpanProcessor=SimpleSpanProcessor, _exporter=normalizing_exporter)
    provider = TracerProvider()
    provider.add_span_processor(processor)

    with provider.get_tracer("test").start_as_current_span("operation"):
        pass

    assert processor.export_health.healthy is False
    provider.shutdown()
