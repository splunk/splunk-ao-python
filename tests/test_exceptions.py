import pytest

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

BODY = b'{"detail": "failed", "echo": "SECRET PROMPT"}'

HTTP_ERRORS = [
    pytest.param(BadRequestError, 400, id="bad-request"),
    pytest.param(AuthenticationError, 401, id="authentication"),
    pytest.param(ForbiddenError, 403, id="forbidden"),
    pytest.param(NotFoundError, 404, id="not-found"),
    pytest.param(ConflictError, 409, id="conflict"),
    pytest.param(RateLimitError, 429, id="rate-limit"),
    pytest.param(ServerError, 500, id="server"),
]


class TestHTTPErrorKeywordArguments:
    @pytest.mark.parametrize(("error_type", "status_code"), HTTP_ERRORS)
    def test_message_and_include_response_replace_the_default_text(
        self, error_type: type[SplunkAOAPIError], status_code: int
    ) -> None:
        # Given / When: an HTTP error with a custom message and without the response in its text
        error = error_type(status_code, BODY, message="Run 7 was not found.", include_response=False)

        # Then: the text holds only the message and the status, and the error keeps the raw body
        assert str(error) == f"Run 7 was not found. (HTTP {status_code})"
        assert error.message == "Run 7 was not found."
        assert error.status_code == status_code
        assert error.content == BODY

    @pytest.mark.parametrize(("error_type", "status_code"), HTTP_ERRORS)
    def test_defaults_keep_the_standard_message_and_the_response(
        self, error_type: type[SplunkAOAPIError], status_code: int
    ) -> None:
        # Given / When: an HTTP error built from the status code and body only
        error = error_type(status_code, BODY)  # type: ignore[call-arg]

        # Then: the text holds the standard message, the status and the decoded body, as before
        assert error.message
        assert str(error) == f"{error.message} (HTTP {status_code})\n\nResponse: {BODY.decode()}"

    def test_base_error_can_omit_the_response(self) -> None:
        # Given / When: a base API error without the response in its text
        error = SplunkAOAPIError(418, BODY, "Unexpected status.", include_response=False)

        # Then: the text omits the body, and the error keeps it
        assert str(error) == "Unexpected status. (HTTP 418)"
        assert error.content == BODY

    def test_not_found_message_path_rejects_the_message_keyword(self) -> None:
        # When / Then: the message path takes its message positionally only
        with pytest.raises(TypeError, match="does not accept a message keyword argument"):
            NotFoundError("a message", message="another message")  # type: ignore[call-overload]


def test_invalid_response_error_text_holds_violations_and_never_a_body() -> None:
    # Given / When: a contract violation on a successful response
    error = InvalidResponseError(
        "/projects/{project_id}/simulation-scenarios/query", 200, [("scenarios.0.id", "uuid_parsing")]
    )

    # Then: the text names the route and the violation, and the error holds no body
    assert str(error) == (
        "The Splunk AO API returned a response that does not match the API contract for "
        "/projects/{project_id}/simulation-scenarios/query (scenarios.0.id: uuid_parsing) (HTTP 200)"
    )
    assert error.content == b""
    assert error.errors == (("scenarios.0.id", "uuid_parsing"),)
