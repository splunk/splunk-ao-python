"""Splunk AO SDK exceptions."""

from collections.abc import Sequence
from typing import Any, overload

__all__ = [
    "AuthenticationError",
    "BadRequestError",
    "ConflictError",
    "ForbiddenError",
    "InvalidResponseError",
    "NotFoundError",
    "PreconditionFailedError",
    "RateLimitError",
    "ServerError",
    "SplunkAOAPIError",
    "SplunkAOLoggerException",
]

# Sentinel for "argument not provided" so the message overload of NotFoundError can
# reject _any_ explicit second argument (including ``b""``), not just non-empty bytes.
_UNSET: Any = object()


class SplunkAOLoggerException(Exception):
    """Exception raised by SplunkAOLogger."""


class SplunkAOAPIError(Exception):
    """Base class for Splunk AO API HTTP errors with actionable messages.

    Parameters
    ----------
    status_code : int
        The HTTP status code of the response.
    content : bytes
        The raw response body. The error keeps it in ``content``.
    message : str
        An actionable description of the failure.
    include_response : bool, optional
        When ``True`` (the default), the error text ends with the decoded response body. Set it to ``False`` when the
        body can hold prompts or other user content.

    Notes
    -----
    The HTTP subclasses take ``message`` and ``include_response`` as keyword-only arguments. Without ``message``, each
    subclass uses its own default message.
    """

    def __init__(self, status_code: int, content: bytes, message: str, *, include_response: bool = True):
        self.status_code = status_code
        self.content = content
        self.message = message
        text = f"{message} (HTTP {status_code})"
        if include_response:
            text = f"{text}\n\nResponse: {content.decode(errors='ignore')}"
        super().__init__(text)


class BadRequestError(SplunkAOAPIError):
    """HTTP 400 - The request was malformed or invalid."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message if message is not None else "Bad request. Check your request parameters and body format.",
            include_response=include_response,
        )


class AuthenticationError(SplunkAOAPIError):
    """HTTP 401 - Authentication failed."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else (
                "Authentication failed. Check your API key is valid and not expired. "
                "Set via SPLUNK_AO_API_KEY environment variable or pass api_key= when initializing the client."
            ),
            include_response=include_response,
        )


class ForbiddenError(SplunkAOAPIError):
    """HTTP 403 - Insufficient permissions."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else (
                "Permission denied. Your API key doesn't have access to this resource. "
                "Check your organization and project permissions."
            ),
            include_response=include_response,
        )


class NotFoundError(SplunkAOAPIError):
    r"""HTTP 404 - Resource not found.

    Parameters
    ----------
    status_code_or_message : int | str
        Either an HTTP status code (``int``, paired with ``content``) or a
        full message string (``str``, used on its own).
    content : bytes, optional
        Raw response body. Only valid alongside an ``int`` status code; on the
        message path it must be omitted.
    message : str, optional
        Keyword-only. Replaces the standard message on the status-code path.
        The message path does not accept it.
    include_response : bool, optional
        Keyword-only. On the status-code path, ``False`` keeps the response
        body out of the error text. ``content`` still holds the body.

    Notes
    -----
    Two construction paths are supported, exposed via ``@overload`` so type
    checkers see the right shape per call site:

    - ``NotFoundError(status_code, content)`` — built from an HTTP 404 response
      by the generated client. Uses the standard "Resource not found…" message.
    - ``NotFoundError(message)`` — built from an SDK-level lookup that has no
      HTTP response (e.g. resolving a project from env vars). The string is the
      full message; no ``content`` argument is accepted.

    The runtime constructor also enforces the contract. The following all raise
    ``TypeError`` instead of producing nonsensical state:

    - Mixing shapes: ``NotFoundError("msg", b"")`` / ``NotFoundError("msg", b"body")`` /
      ``NotFoundError("msg", message="other")``
    - Passing ``None``: ``NotFoundError(None)``
    - Passing ``bool``: ``NotFoundError(True, b"x")`` (``bool`` is technically an
      ``int`` subclass but is rejected explicitly to avoid silent acceptance)

    Examples
    --------
    >>> NotFoundError(404, b'{"detail": ...}')  # HTTP response path
    >>> NotFoundError(404, b'{"detail": ...}', message="Run 7 was not found.", include_response=False)
    >>> NotFoundError('Project "foo" not found.')  # SDK lookup path
    """

    @overload
    def __init__(self, message: str, /) -> None: ...
    @overload
    def __init__(
        self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True
    ) -> None: ...

    def __init__(
        self,
        status_code_or_message: int | str,
        content: bytes = _UNSET,
        *,
        message: str | None = None,
        include_response: bool = True,
    ) -> None:
        if isinstance(status_code_or_message, str):
            if content is not _UNSET:
                raise TypeError(
                    "NotFoundError(message) does not accept a content argument. "
                    "Use NotFoundError(status_code, content) for HTTP-style construction."
                )
            if message is not None:
                raise TypeError(
                    "NotFoundError(message) does not accept a message keyword argument. "
                    "Pass the message as the only positional argument."
                )
            self.status_code = 404
            self.content = b""
            self.message = status_code_or_message
            Exception.__init__(self, status_code_or_message)
        # mypy narrows to ``int`` here from the ``int | str`` annotation, so the
        # ``not isinstance(..., bool)`` half looks redundant statically — but at
        # runtime ``bool`` is an ``int`` subclass, so this guard is real
        # protection against callers passing ``True``/``False`` accidentally.
        elif isinstance(status_code_or_message, int) and not isinstance(  # type: ignore[redundant-expr]
            status_code_or_message, bool
        ):
            super().__init__(
                status_code_or_message,
                b"" if content is _UNSET else content,
                message
                if message is not None
                else (
                    "Resource not found. The requested project, dataset, or resource doesn't exist. "
                    "Verify the ID or name is correct."
                ),
                include_response=include_response,
            )
        else:
            raise TypeError(
                "NotFoundError requires either (status_code: int, content: bytes) "
                f"or (message: str); got {type(status_code_or_message).__name__}."
            )


class ConflictError(SplunkAOAPIError):
    """HTTP 409 - Resource conflict."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else (
                "Resource conflict. A resource with this name or ID already exists, "
                "or the operation conflicts with the current state."
            ),
            include_response=include_response,
        )


class PreconditionFailedError(SplunkAOAPIError):
    """HTTP 412 - A precondition of the request does not hold.

    For example, an ``If-Match`` version does not match the current version of the resource. Read the resource again,
    then retry.
    """

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else "Precondition failed. The resource changed after you read it. Read it again, then retry.",
            include_response=include_response,
        )


class RateLimitError(SplunkAOAPIError):
    """HTTP 429 - Rate limit exceeded."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else (
                "Rate limit exceeded. Too many requests. Please wait before retrying. "
                "Consider adding delays between API calls."
            ),
            include_response=include_response,
        )


class ServerError(SplunkAOAPIError):
    """HTTP 5xx - Server-side error."""

    def __init__(self, status_code: int, content: bytes, *, message: str | None = None, include_response: bool = True):
        super().__init__(
            status_code,
            content,
            message
            if message is not None
            else (
                "Server error. The Splunk AO API encountered an internal error. "
                "Please try again later or contact support if the issue persists."
            ),
            include_response=include_response,
        )


class InvalidResponseError(SplunkAOAPIError):
    """A successful response did not match the documented API contract.

    The error never holds the response body, because the body can hold prompts or other user content.

    Parameters
    ----------
    path : str
        The route template of the request, for example ``/projects/{project_id}/simulation-scenarios/query``.
    status_code : int
        The HTTP status code of the response.
    errors : Sequence[tuple[str, str]], optional
        One ``(location, error_type)`` pair per contract violation, for example ``("actor_brief_count", "int_type")``.
    reason : str, optional
        A short description of a violation that has no location.
    """

    def __init__(
        self, path: str, status_code: int, errors: Sequence[tuple[str, str]] = (), reason: str | None = None
    ) -> None:
        self.path = path
        self.errors = tuple(errors)
        details = [f"{location or '<root>'}: {error_type}" for location, error_type in self.errors]
        if reason:
            details.insert(0, reason)
        message = f"The Splunk AO API returned a response that does not match the API contract for {path}"
        if details:
            message = f"{message} ({'; '.join(details)})"
        super().__init__(status_code, b"", message, include_response=False)
