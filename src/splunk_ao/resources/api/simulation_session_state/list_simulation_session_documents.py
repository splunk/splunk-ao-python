from http import HTTPStatus
from typing import Any, Optional
from uuid import UUID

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
from ...models.http_validation_error import HTTPValidationError
from ...models.list_simulation_session_documents_response import ListSimulationSessionDocumentsResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    *,
    limit: int | Unset = 100,
    starting_after: None | str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    params: dict[str, Any] = {}

    params["limit"] = limit

    json_starting_after: None | str | Unset
    if isinstance(starting_after, Unset):
        json_starting_after = UNSET
    else:
        json_starting_after = starting_after
    params["starting_after"] = json_starting_after

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.GET,
        "return_raw_response": True,
        "path": "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs/{run_id}/sessions/{session_id}/state/collections/{collection}/documents".format(
            project_id=project_id, scenario_id=scenario_id, run_id=run_id, session_id=session_id, collection=collection
        ),
        "params": params,
    }

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(
    *, client: ApiClient, response: httpx.Response
) -> HTTPValidationError | ListSimulationSessionDocumentsResponse:
    if response.status_code == 200:
        response_200 = ListSimulationSessionDocumentsResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | ListSimulationSessionDocumentsResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    *,
    client: ApiClient,
    limit: int | Unset = 100,
    starting_after: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | ListSimulationSessionDocumentsResponse]:
    """List Simulation Session Documents

     List the documents of a collection of the session's state, in key order.

    A page holds at most `limit` documents and at most 1 MiB. A collection with no documents returns an
    empty list.
    Pass `next_starting_after` of a page as `starting_after` to get the next page.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        limit (int | Unset):  Default: 100.
        starting_after (None | str | Unset): Return the documents after this key.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | ListSimulationSessionDocumentsResponse]
    """

    kwargs = _get_kwargs(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        limit=limit,
        starting_after=starting_after,
    )

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    *,
    client: ApiClient,
    limit: int | Unset = 100,
    starting_after: None | str | Unset = UNSET,
) -> Optional[HTTPValidationError | ListSimulationSessionDocumentsResponse]:
    """List Simulation Session Documents

     List the documents of a collection of the session's state, in key order.

    A page holds at most `limit` documents and at most 1 MiB. A collection with no documents returns an
    empty list.
    Pass `next_starting_after` of a page as `starting_after` to get the next page.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        limit (int | Unset):  Default: 100.
        starting_after (None | str | Unset): Return the documents after this key.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | ListSimulationSessionDocumentsResponse
    """

    return sync_detailed(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        client=client,
        limit=limit,
        starting_after=starting_after,
    ).parsed


async def asyncio_detailed(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    *,
    client: ApiClient,
    limit: int | Unset = 100,
    starting_after: None | str | Unset = UNSET,
) -> Response[HTTPValidationError | ListSimulationSessionDocumentsResponse]:
    """List Simulation Session Documents

     List the documents of a collection of the session's state, in key order.

    A page holds at most `limit` documents and at most 1 MiB. A collection with no documents returns an
    empty list.
    Pass `next_starting_after` of a page as `starting_after` to get the next page.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        limit (int | Unset):  Default: 100.
        starting_after (None | str | Unset): Return the documents after this key.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | ListSimulationSessionDocumentsResponse]
    """

    kwargs = _get_kwargs(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        limit=limit,
        starting_after=starting_after,
    )

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    *,
    client: ApiClient,
    limit: int | Unset = 100,
    starting_after: None | str | Unset = UNSET,
) -> Optional[HTTPValidationError | ListSimulationSessionDocumentsResponse]:
    """List Simulation Session Documents

     List the documents of a collection of the session's state, in key order.

    A page holds at most `limit` documents and at most 1 MiB. A collection with no documents returns an
    empty list.
    Pass `next_starting_after` of a page as `starting_after` to get the next page.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        limit (int | Unset):  Default: 100.
        starting_after (None | str | Unset): Return the documents after this key.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | ListSimulationSessionDocumentsResponse
    """

    return (
        await asyncio_detailed(
            project_id=project_id,
            scenario_id=scenario_id,
            run_id=run_id,
            session_id=session_id,
            collection=collection,
            client=client,
            limit=limit,
            starting_after=starting_after,
        )
    ).parsed
