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
from ...models.assign_records_to_annotators_request import AssignRecordsToAnnotatorsRequest
from ...models.assign_records_to_annotators_response import AssignRecordsToAnnotatorsResponse
from ...models.http_validation_error import HTTPValidationError
from ...types import Response


def _get_kwargs(queue_id: str, *, body: AssignRecordsToAnnotatorsRequest) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.PUT,
        "return_raw_response": True,
        "path": "/annotation_queues/{queue_id}/records/assignments".format(queue_id=queue_id),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(
    *, client: ApiClient, response: httpx.Response
) -> AssignRecordsToAnnotatorsResponse | HTTPValidationError:
    if response.status_code == 200:
        response_200 = AssignRecordsToAnnotatorsResponse.from_dict(response.json())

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
) -> Response[AssignRecordsToAnnotatorsResponse | HTTPValidationError]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    queue_id: str, *, client: ApiClient, body: AssignRecordsToAnnotatorsRequest
) -> Response[AssignRecordsToAnnotatorsResponse | HTTPValidationError]:
    """Assign Records To Annotators

     Assign queue records to annotators. This only adds assignments and never removes any.

    The request selects records by record IDs or by a filter tree, across all project/run pairs in the
    queue,
    and names the annotators to assign. Every selected record gets every named annotator.
    The write is all or nothing: on any error nothing is assigned.

    Permission checks:
    - User must have UPDATE permission on the annotation queue
    - User must be the owner of the queue. An org admin who is not the owner gets 403.
    - Each user must be an owner or an annotator of the queue, or the request returns 422.

    Args:
        queue_id (str):
        body (AssignRecordsToAnnotatorsRequest): Request to assign queue records to annotators. It
            only adds assignments and never removes any.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[AssignRecordsToAnnotatorsResponse | HTTPValidationError]
    """

    kwargs = _get_kwargs(queue_id=queue_id, body=body)

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    queue_id: str, *, client: ApiClient, body: AssignRecordsToAnnotatorsRequest
) -> Optional[AssignRecordsToAnnotatorsResponse | HTTPValidationError]:
    """Assign Records To Annotators

     Assign queue records to annotators. This only adds assignments and never removes any.

    The request selects records by record IDs or by a filter tree, across all project/run pairs in the
    queue,
    and names the annotators to assign. Every selected record gets every named annotator.
    The write is all or nothing: on any error nothing is assigned.

    Permission checks:
    - User must have UPDATE permission on the annotation queue
    - User must be the owner of the queue. An org admin who is not the owner gets 403.
    - Each user must be an owner or an annotator of the queue, or the request returns 422.

    Args:
        queue_id (str):
        body (AssignRecordsToAnnotatorsRequest): Request to assign queue records to annotators. It
            only adds assignments and never removes any.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        AssignRecordsToAnnotatorsResponse | HTTPValidationError
    """

    return sync_detailed(queue_id=queue_id, client=client, body=body).parsed


async def asyncio_detailed(
    queue_id: str, *, client: ApiClient, body: AssignRecordsToAnnotatorsRequest
) -> Response[AssignRecordsToAnnotatorsResponse | HTTPValidationError]:
    """Assign Records To Annotators

     Assign queue records to annotators. This only adds assignments and never removes any.

    The request selects records by record IDs or by a filter tree, across all project/run pairs in the
    queue,
    and names the annotators to assign. Every selected record gets every named annotator.
    The write is all or nothing: on any error nothing is assigned.

    Permission checks:
    - User must have UPDATE permission on the annotation queue
    - User must be the owner of the queue. An org admin who is not the owner gets 403.
    - Each user must be an owner or an annotator of the queue, or the request returns 422.

    Args:
        queue_id (str):
        body (AssignRecordsToAnnotatorsRequest): Request to assign queue records to annotators. It
            only adds assignments and never removes any.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[AssignRecordsToAnnotatorsResponse | HTTPValidationError]
    """

    kwargs = _get_kwargs(queue_id=queue_id, body=body)

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    queue_id: str, *, client: ApiClient, body: AssignRecordsToAnnotatorsRequest
) -> Optional[AssignRecordsToAnnotatorsResponse | HTTPValidationError]:
    """Assign Records To Annotators

     Assign queue records to annotators. This only adds assignments and never removes any.

    The request selects records by record IDs or by a filter tree, across all project/run pairs in the
    queue,
    and names the annotators to assign. Every selected record gets every named annotator.
    The write is all or nothing: on any error nothing is assigned.

    Permission checks:
    - User must have UPDATE permission on the annotation queue
    - User must be the owner of the queue. An org admin who is not the owner gets 403.
    - Each user must be an owner or an annotator of the queue, or the request returns 422.

    Args:
        queue_id (str):
        body (AssignRecordsToAnnotatorsRequest): Request to assign queue records to annotators. It
            only adds assignments and never removes any.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        AssignRecordsToAnnotatorsResponse | HTTPValidationError
    """

    return (await asyncio_detailed(queue_id=queue_id, client=client, body=body)).parsed
