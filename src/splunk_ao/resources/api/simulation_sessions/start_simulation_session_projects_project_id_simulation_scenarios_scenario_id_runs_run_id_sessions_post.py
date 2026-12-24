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
from ...models.simulation_session_start_request import SimulationSessionStartRequest
from ...models.simulation_session_start_response import SimulationSessionStartResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    project_id: str, scenario_id: str, run_id: UUID, *, body: None | SimulationSessionStartRequest | Unset
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.POST,
        "return_raw_response": True,
        "path": "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs/{run_id}/sessions".format(
            project_id=project_id, scenario_id=scenario_id, run_id=run_id
        ),
    }

    _kwargs["json"]: dict[str, Any] | None | Unset
    if isinstance(body, Unset):
        _kwargs["json"] = UNSET
    elif isinstance(body, SimulationSessionStartRequest):
        _kwargs["json"] = body.to_dict()
    else:
        _kwargs["json"] = body

    headers["Content-Type"] = "application/json"

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(
    *, client: ApiClient, response: httpx.Response
) -> HTTPValidationError | SimulationSessionStartResponse:
    if response.status_code == 200:
        response_200 = SimulationSessionStartResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | SimulationSessionStartResponse]:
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
    *,
    client: ApiClient,
    body: None | SimulationSessionStartRequest | Unset,
) -> Response[HTTPValidationError | SimulationSessionStartResponse]:
    """Start Simulation Session

     Start a session of a simulation run, with an optional initial state.

    The server picks the actor brief that the session plays: the run's briefs in turn, in snapshot
    order. So a client
    that starts one session for each of the run's N briefs plays each brief once. The request body is
    optional.

    The body must fit in the API's request body limit, 16 MiB by default. JSON that escapes non-ASCII
    characters can
    take up to three times the stored size of the state, so a large initial state can be over this
    limit. To store more,
    write the other documents through the state routes after the start.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        body (None | SimulationSessionStartRequest | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationSessionStartResponse]
    """

    kwargs = _get_kwargs(project_id=project_id, scenario_id=scenario_id, run_id=run_id, body=body)

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    *,
    client: ApiClient,
    body: None | SimulationSessionStartRequest | Unset,
) -> Optional[HTTPValidationError | SimulationSessionStartResponse]:
    """Start Simulation Session

     Start a session of a simulation run, with an optional initial state.

    The server picks the actor brief that the session plays: the run's briefs in turn, in snapshot
    order. So a client
    that starts one session for each of the run's N briefs plays each brief once. The request body is
    optional.

    The body must fit in the API's request body limit, 16 MiB by default. JSON that escapes non-ASCII
    characters can
    take up to three times the stored size of the state, so a large initial state can be over this
    limit. To store more,
    write the other documents through the state routes after the start.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        body (None | SimulationSessionStartRequest | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationSessionStartResponse
    """

    return sync_detailed(project_id=project_id, scenario_id=scenario_id, run_id=run_id, client=client, body=body).parsed


async def asyncio_detailed(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    *,
    client: ApiClient,
    body: None | SimulationSessionStartRequest | Unset,
) -> Response[HTTPValidationError | SimulationSessionStartResponse]:
    """Start Simulation Session

     Start a session of a simulation run, with an optional initial state.

    The server picks the actor brief that the session plays: the run's briefs in turn, in snapshot
    order. So a client
    that starts one session for each of the run's N briefs plays each brief once. The request body is
    optional.

    The body must fit in the API's request body limit, 16 MiB by default. JSON that escapes non-ASCII
    characters can
    take up to three times the stored size of the state, so a large initial state can be over this
    limit. To store more,
    write the other documents through the state routes after the start.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        body (None | SimulationSessionStartRequest | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationSessionStartResponse]
    """

    kwargs = _get_kwargs(project_id=project_id, scenario_id=scenario_id, run_id=run_id, body=body)

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    *,
    client: ApiClient,
    body: None | SimulationSessionStartRequest | Unset,
) -> Optional[HTTPValidationError | SimulationSessionStartResponse]:
    """Start Simulation Session

     Start a session of a simulation run, with an optional initial state.

    The server picks the actor brief that the session plays: the run's briefs in turn, in snapshot
    order. So a client
    that starts one session for each of the run's N briefs plays each brief once. The request body is
    optional.

    The body must fit in the API's request body limit, 16 MiB by default. JSON that escapes non-ASCII
    characters can
    take up to three times the stored size of the state, so a large initial state can be over this
    limit. To store more,
    write the other documents through the state routes after the start.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        body (None | SimulationSessionStartRequest | Unset):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationSessionStartResponse
    """

    return (
        await asyncio_detailed(project_id=project_id, scenario_id=scenario_id, run_id=run_id, client=client, body=body)
    ).parsed
