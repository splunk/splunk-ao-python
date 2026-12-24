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
from ...models.http_validation_error import HTTPValidationError
from ...models.simulation_run_start_request import SimulationRunStartRequest
from ...models.simulation_run_start_response import SimulationRunStartResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(project_id: str, scenario_id: str, *, body: SimulationRunStartRequest | Unset) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.POST,
        "return_raw_response": True,
        "path": "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs".format(
            project_id=project_id, scenario_id=scenario_id
        ),
    }

    _kwargs["json"]: dict[str, Any] | Unset = UNSET
    if not isinstance(body, Unset):
        _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(*, client: ApiClient, response: httpx.Response) -> HTTPValidationError | SimulationRunStartResponse:
    if response.status_code == 200:
        response_200 = SimulationRunStartResponse.from_dict(response.json())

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
) -> Response[HTTPValidationError | SimulationRunStartResponse]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    project_id: str, scenario_id: str, *, client: ApiClient, body: SimulationRunStartRequest | Unset
) -> Response[HTTPValidationError | SimulationRunStartResponse]:
    """Start Simulation Run

     Start a simulation run of the scenario.

    The run executes a snapshot of the scenario as it is now.
    The response includes the snapshot's brief count and the agent stream for the run's telemetry.

    Args:
        project_id (str):
        scenario_id (str):
        body (SimulationRunStartRequest | Unset): Start body. Every field is optional.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationRunStartResponse]
    """

    kwargs = _get_kwargs(project_id=project_id, scenario_id=scenario_id, body=body)

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    project_id: str, scenario_id: str, *, client: ApiClient, body: SimulationRunStartRequest | Unset
) -> Optional[HTTPValidationError | SimulationRunStartResponse]:
    """Start Simulation Run

     Start a simulation run of the scenario.

    The run executes a snapshot of the scenario as it is now.
    The response includes the snapshot's brief count and the agent stream for the run's telemetry.

    Args:
        project_id (str):
        scenario_id (str):
        body (SimulationRunStartRequest | Unset): Start body. Every field is optional.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationRunStartResponse
    """

    return sync_detailed(project_id=project_id, scenario_id=scenario_id, client=client, body=body).parsed


async def asyncio_detailed(
    project_id: str, scenario_id: str, *, client: ApiClient, body: SimulationRunStartRequest | Unset
) -> Response[HTTPValidationError | SimulationRunStartResponse]:
    """Start Simulation Run

     Start a simulation run of the scenario.

    The run executes a snapshot of the scenario as it is now.
    The response includes the snapshot's brief count and the agent stream for the run's telemetry.

    Args:
        project_id (str):
        scenario_id (str):
        body (SimulationRunStartRequest | Unset): Start body. Every field is optional.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationRunStartResponse]
    """

    kwargs = _get_kwargs(project_id=project_id, scenario_id=scenario_id, body=body)

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    project_id: str, scenario_id: str, *, client: ApiClient, body: SimulationRunStartRequest | Unset
) -> Optional[HTTPValidationError | SimulationRunStartResponse]:
    """Start Simulation Run

     Start a simulation run of the scenario.

    The run executes a snapshot of the scenario as it is now.
    The response includes the snapshot's brief count and the agent stream for the run's telemetry.

    Args:
        project_id (str):
        scenario_id (str):
        body (SimulationRunStartRequest | Unset): Start body. Every field is optional.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationRunStartResponse
    """

    return (await asyncio_detailed(project_id=project_id, scenario_id=scenario_id, client=client, body=body)).parsed
