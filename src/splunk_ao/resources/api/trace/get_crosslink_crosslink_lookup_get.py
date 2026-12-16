import datetime
from http import HTTPStatus
from typing import Any, Optional

import httpx

from galileo_core.constants.request_method import RequestMethod
from galileo_core.helpers.api_client import ApiClient
from splunk_ao.exceptions import (
    AuthenticationError,
    BadRequestError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    ServerError,
)
from splunk_ao.utils.headers_data import get_sdk_header

from ... import errors
from ...models.crosslink_lookup_response import CrosslinkLookupResponse
from ...models.http_validation_error import HTTPValidationError
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    org_id: int,
    start_time: datetime.datetime,
    trace_id: None | str | Unset = UNSET,
    span_id: None | str | Unset = UNSET,
    ao_project_id: None | str | Unset = UNSET,
    ao_project_name: None | str | Unset = UNSET,
    ao_logstream_id: None | str | Unset = UNSET,
    ao_logstream_name: None | str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    params: dict[str, Any] = {}

    params["org_id"] = org_id

    json_start_time = start_time.isoformat()
    params["start_time"] = json_start_time

    json_trace_id: None | str | Unset
    if isinstance(trace_id, Unset):
        json_trace_id = UNSET
    else:
        json_trace_id = trace_id
    params["trace_id"] = json_trace_id

    json_span_id: None | str | Unset
    if isinstance(span_id, Unset):
        json_span_id = UNSET
    else:
        json_span_id = span_id
    params["span_id"] = json_span_id

    json_ao_project_id: None | str | Unset
    if isinstance(ao_project_id, Unset):
        json_ao_project_id = UNSET
    else:
        json_ao_project_id = ao_project_id
    params["ao_project_id"] = json_ao_project_id

    json_ao_project_name: None | str | Unset
    if isinstance(ao_project_name, Unset):
        json_ao_project_name = UNSET
    else:
        json_ao_project_name = ao_project_name
    params["ao_project_name"] = json_ao_project_name

    json_ao_logstream_id: None | str | Unset
    if isinstance(ao_logstream_id, Unset):
        json_ao_logstream_id = UNSET
    else:
        json_ao_logstream_id = ao_logstream_id
    params["ao_logstream_id"] = json_ao_logstream_id

    json_ao_logstream_name: None | str | Unset
    if isinstance(ao_logstream_name, Unset):
        json_ao_logstream_name = UNSET
    else:
        json_ao_logstream_name = ao_logstream_name
    params["ao_logstream_name"] = json_ao_logstream_name

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.GET,
        "return_raw_response": True,
        "path": "/crosslink/lookup",
        "params": params,
    }

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(*, client: ApiClient, response: httpx.Response) -> CrosslinkLookupResponse | HTTPValidationError:
    if response.status_code == 200:
        response_200 = CrosslinkLookupResponse.from_dict(response.json())

        return response_200

    if response.status_code == 422:
        response_422 = HTTPValidationError.from_dict(response.json())

        return response_422

    # Handle common HTTP errors with actionable messages
    if response.status_code == 400:
        raise BadRequestError(response.status_code, response.content)
    if response.status_code == 401:
        raise AuthenticationError(response.status_code, response.content)
    if response.status_code == 403:
        raise ForbiddenError(response.status_code, response.content)
    if response.status_code == 404:
        raise NotFoundError(response.status_code, response.content)
    if response.status_code == 409:
        raise ConflictError(response.status_code, response.content)
    if response.status_code == 429:
        raise RateLimitError(response.status_code, response.content)
    if response.status_code >= 500:
        raise ServerError(response.status_code, response.content)
    raise errors.UnexpectedStatus(response.status_code, response.content)


def _build_response(
    *, client: ApiClient, response: httpx.Response
) -> Response[CrosslinkLookupResponse | HTTPValidationError]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: ApiClient,
    org_id: int,
    start_time: datetime.datetime,
    trace_id: None | str | Unset = UNSET,
    span_id: None | str | Unset = UNSET,
    ao_project_id: None | str | Unset = UNSET,
    ao_project_name: None | str | Unset = UNSET,
    ao_logstream_id: None | str | Unset = UNSET,
    ao_logstream_name: None | str | Unset = UNSET,
) -> Response[CrosslinkLookupResponse | HTTPValidationError]:
    """Get Crosslink

     Resolve APM-supplied OTel identifiers to the AO deep link for that trace or span.

    Args:
        org_id (int): O11y org ID (int64), encoded and matched against organizations.external_id.
        start_time (datetime.datetime): The target record's own start time: the span's own start
            for a span link, or its root span's start for a trace link. Narrows the ClickHouse lookup
            to a point query.
        trace_id (None | str | Unset): OTel trace ID (32-char hex). Resolves the trace node.
        span_id (None | str | Unset): OTel span ID (16-char hex). Resolves the span node.
        ao_project_id (None | str | Unset): AO project ID, when APM already has it.
        ao_project_name (None | str | Unset): AO project name, when APM has a name but not an ID.
        ao_logstream_id (None | str | Unset): AO log stream ID, when APM already has it.
        ao_logstream_name (None | str | Unset): AO log stream name, when APM has a name but not an
            ID.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CrosslinkLookupResponse | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        org_id=org_id,
        start_time=start_time,
        trace_id=trace_id,
        span_id=span_id,
        ao_project_id=ao_project_id,
        ao_project_name=ao_project_name,
        ao_logstream_id=ao_logstream_id,
        ao_logstream_name=ao_logstream_name,
    )

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    *,
    client: ApiClient,
    org_id: int,
    start_time: datetime.datetime,
    trace_id: None | str | Unset = UNSET,
    span_id: None | str | Unset = UNSET,
    ao_project_id: None | str | Unset = UNSET,
    ao_project_name: None | str | Unset = UNSET,
    ao_logstream_id: None | str | Unset = UNSET,
    ao_logstream_name: None | str | Unset = UNSET,
) -> Optional[CrosslinkLookupResponse | HTTPValidationError]:
    """Get Crosslink

     Resolve APM-supplied OTel identifiers to the AO deep link for that trace or span.

    Args:
        org_id (int): O11y org ID (int64), encoded and matched against organizations.external_id.
        start_time (datetime.datetime): The target record's own start time: the span's own start
            for a span link, or its root span's start for a trace link. Narrows the ClickHouse lookup
            to a point query.
        trace_id (None | str | Unset): OTel trace ID (32-char hex). Resolves the trace node.
        span_id (None | str | Unset): OTel span ID (16-char hex). Resolves the span node.
        ao_project_id (None | str | Unset): AO project ID, when APM already has it.
        ao_project_name (None | str | Unset): AO project name, when APM has a name but not an ID.
        ao_logstream_id (None | str | Unset): AO log stream ID, when APM already has it.
        ao_logstream_name (None | str | Unset): AO log stream name, when APM has a name but not an
            ID.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CrosslinkLookupResponse | HTTPValidationError
    """

    return sync_detailed(
        client=client,
        org_id=org_id,
        start_time=start_time,
        trace_id=trace_id,
        span_id=span_id,
        ao_project_id=ao_project_id,
        ao_project_name=ao_project_name,
        ao_logstream_id=ao_logstream_id,
        ao_logstream_name=ao_logstream_name,
    ).parsed


async def asyncio_detailed(
    *,
    client: ApiClient,
    org_id: int,
    start_time: datetime.datetime,
    trace_id: None | str | Unset = UNSET,
    span_id: None | str | Unset = UNSET,
    ao_project_id: None | str | Unset = UNSET,
    ao_project_name: None | str | Unset = UNSET,
    ao_logstream_id: None | str | Unset = UNSET,
    ao_logstream_name: None | str | Unset = UNSET,
) -> Response[CrosslinkLookupResponse | HTTPValidationError]:
    """Get Crosslink

     Resolve APM-supplied OTel identifiers to the AO deep link for that trace or span.

    Args:
        org_id (int): O11y org ID (int64), encoded and matched against organizations.external_id.
        start_time (datetime.datetime): The target record's own start time: the span's own start
            for a span link, or its root span's start for a trace link. Narrows the ClickHouse lookup
            to a point query.
        trace_id (None | str | Unset): OTel trace ID (32-char hex). Resolves the trace node.
        span_id (None | str | Unset): OTel span ID (16-char hex). Resolves the span node.
        ao_project_id (None | str | Unset): AO project ID, when APM already has it.
        ao_project_name (None | str | Unset): AO project name, when APM has a name but not an ID.
        ao_logstream_id (None | str | Unset): AO log stream ID, when APM already has it.
        ao_logstream_name (None | str | Unset): AO log stream name, when APM has a name but not an
            ID.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[CrosslinkLookupResponse | HTTPValidationError]
    """

    kwargs = _get_kwargs(
        org_id=org_id,
        start_time=start_time,
        trace_id=trace_id,
        span_id=span_id,
        ao_project_id=ao_project_id,
        ao_project_name=ao_project_name,
        ao_logstream_id=ao_logstream_id,
        ao_logstream_name=ao_logstream_name,
    )

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: ApiClient,
    org_id: int,
    start_time: datetime.datetime,
    trace_id: None | str | Unset = UNSET,
    span_id: None | str | Unset = UNSET,
    ao_project_id: None | str | Unset = UNSET,
    ao_project_name: None | str | Unset = UNSET,
    ao_logstream_id: None | str | Unset = UNSET,
    ao_logstream_name: None | str | Unset = UNSET,
) -> Optional[CrosslinkLookupResponse | HTTPValidationError]:
    """Get Crosslink

     Resolve APM-supplied OTel identifiers to the AO deep link for that trace or span.

    Args:
        org_id (int): O11y org ID (int64), encoded and matched against organizations.external_id.
        start_time (datetime.datetime): The target record's own start time: the span's own start
            for a span link, or its root span's start for a trace link. Narrows the ClickHouse lookup
            to a point query.
        trace_id (None | str | Unset): OTel trace ID (32-char hex). Resolves the trace node.
        span_id (None | str | Unset): OTel span ID (16-char hex). Resolves the span node.
        ao_project_id (None | str | Unset): AO project ID, when APM already has it.
        ao_project_name (None | str | Unset): AO project name, when APM has a name but not an ID.
        ao_logstream_id (None | str | Unset): AO log stream ID, when APM already has it.
        ao_logstream_name (None | str | Unset): AO log stream name, when APM has a name but not an
            ID.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        CrosslinkLookupResponse | HTTPValidationError
    """

    return (
        await asyncio_detailed(
            client=client,
            org_id=org_id,
            start_time=start_time,
            trace_id=trace_id,
            span_id=span_id,
            ao_project_id=ao_project_id,
            ao_project_name=ao_project_name,
            ao_logstream_id=ao_logstream_id,
            ao_logstream_name=ao_logstream_name,
        )
    ).parsed
