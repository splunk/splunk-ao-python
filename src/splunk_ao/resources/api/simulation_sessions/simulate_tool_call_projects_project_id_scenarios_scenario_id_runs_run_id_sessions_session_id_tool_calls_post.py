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
from ...models.simulation_tool_call_boolean_result import SimulationToolCallBooleanResult
from ...models.simulation_tool_call_number_result import SimulationToolCallNumberResult
from ...models.simulation_tool_call_object_result import SimulationToolCallObjectResult
from ...models.simulation_tool_call_simulate_request import SimulationToolCallSimulateRequest
from ...models.simulation_tool_call_string_result import SimulationToolCallStringResult
from ...types import Response


def _get_kwargs(
    project_id: str, scenario_id: str, run_id: UUID, session_id: UUID, *, body: SimulationToolCallSimulateRequest
) -> dict[str, Any]:
    headers: dict[str, Any] = {}

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.POST,
        "return_raw_response": True,
        "path": "/projects/{project_id}/scenarios/{scenario_id}/runs/{run_id}/sessions/{session_id}/tool_calls".format(
            project_id=project_id, scenario_id=scenario_id, run_id=run_id, session_id=session_id
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/json"

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(
    *, client: ApiClient, response: httpx.Response
) -> (
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
):
    if response.status_code == 200:

        def _parse_response_200(
            data: object,
        ) -> (
            SimulationToolCallBooleanResult
            | SimulationToolCallNumberResult
            | SimulationToolCallObjectResult
            | SimulationToolCallStringResult
        ):
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                componentsschemas_simulation_tool_call_simulate_response_type_0 = (
                    SimulationToolCallStringResult.from_dict(data)
                )

                return componentsschemas_simulation_tool_call_simulate_response_type_0
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                componentsschemas_simulation_tool_call_simulate_response_type_1 = (
                    SimulationToolCallBooleanResult.from_dict(data)
                )

                return componentsschemas_simulation_tool_call_simulate_response_type_1
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                componentsschemas_simulation_tool_call_simulate_response_type_2 = (
                    SimulationToolCallNumberResult.from_dict(data)
                )

                return componentsschemas_simulation_tool_call_simulate_response_type_2
            except:  # noqa: E722
                pass
            if not isinstance(data, dict):
                raise TypeError()
            componentsschemas_simulation_tool_call_simulate_response_type_3 = SimulationToolCallObjectResult.from_dict(
                data
            )

            return componentsschemas_simulation_tool_call_simulate_response_type_3

        response_200 = _parse_response_200(response.json())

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
) -> Response[
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
]:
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
    *,
    client: ApiClient,
    body: SimulationToolCallSimulateRequest,
) -> Response[
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
]:
    """Simulate Tool Call

     Simulate the output of a call of one of the run's tools in a session.

    The output follows the tool's `response_format`. Arguments that do not match the tool's
    `arguments_schema` get the
    failure that the tool would return, not an error response. A tool name that the run does not declare
    gets a
    string result that says that the tool does not exist. The tool model gets the session's state, so
    the output can
    agree with the state's documents. A state over 128 KiB as compact JSON gets a 422 error.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        body (SimulationToolCallSimulateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationToolCallBooleanResult | SimulationToolCallNumberResult | SimulationToolCallObjectResult | SimulationToolCallStringResult]
    """

    kwargs = _get_kwargs(
        project_id=project_id, scenario_id=scenario_id, run_id=run_id, session_id=session_id, body=body
    )

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    *,
    client: ApiClient,
    body: SimulationToolCallSimulateRequest,
) -> Optional[
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
]:
    """Simulate Tool Call

     Simulate the output of a call of one of the run's tools in a session.

    The output follows the tool's `response_format`. Arguments that do not match the tool's
    `arguments_schema` get the
    failure that the tool would return, not an error response. A tool name that the run does not declare
    gets a
    string result that says that the tool does not exist. The tool model gets the session's state, so
    the output can
    agree with the state's documents. A state over 128 KiB as compact JSON gets a 422 error.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        body (SimulationToolCallSimulateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationToolCallBooleanResult | SimulationToolCallNumberResult | SimulationToolCallObjectResult | SimulationToolCallStringResult
    """

    return sync_detailed(
        project_id=project_id, scenario_id=scenario_id, run_id=run_id, session_id=session_id, client=client, body=body
    ).parsed


async def asyncio_detailed(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    *,
    client: ApiClient,
    body: SimulationToolCallSimulateRequest,
) -> Response[
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
]:
    """Simulate Tool Call

     Simulate the output of a call of one of the run's tools in a session.

    The output follows the tool's `response_format`. Arguments that do not match the tool's
    `arguments_schema` get the
    failure that the tool would return, not an error response. A tool name that the run does not declare
    gets a
    string result that says that the tool does not exist. The tool model gets the session's state, so
    the output can
    agree with the state's documents. A state over 128 KiB as compact JSON gets a 422 error.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        body (SimulationToolCallSimulateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[HTTPValidationError | SimulationToolCallBooleanResult | SimulationToolCallNumberResult | SimulationToolCallObjectResult | SimulationToolCallStringResult]
    """

    kwargs = _get_kwargs(
        project_id=project_id, scenario_id=scenario_id, run_id=run_id, session_id=session_id, body=body
    )

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    *,
    client: ApiClient,
    body: SimulationToolCallSimulateRequest,
) -> Optional[
    HTTPValidationError
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult
    | SimulationToolCallStringResult
]:
    """Simulate Tool Call

     Simulate the output of a call of one of the run's tools in a session.

    The output follows the tool's `response_format`. Arguments that do not match the tool's
    `arguments_schema` get the
    failure that the tool would return, not an error response. A tool name that the run does not declare
    gets a
    string result that says that the tool does not exist. The tool model gets the session's state, so
    the output can
    agree with the state's documents. A state over 128 KiB as compact JSON gets a 422 error.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        body (SimulationToolCallSimulateRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        HTTPValidationError | SimulationToolCallBooleanResult | SimulationToolCallNumberResult | SimulationToolCallObjectResult | SimulationToolCallStringResult
    """

    return (
        await asyncio_detailed(
            project_id=project_id,
            scenario_id=scenario_id,
            run_id=run_id,
            session_id=session_id,
            client=client,
            body=body,
        )
    ).parsed
