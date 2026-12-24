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
from ...models.patch_simulation_session_document_patch import PatchSimulationSessionDocumentPatch
from ...models.simulation_session_document_response import SimulationSessionDocumentResponse
from ...types import UNSET, Response, Unset


def _get_kwargs(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    key: str,
    *,
    body: PatchSimulationSessionDocumentPatch,
    if_match: None | str | Unset = UNSET,
) -> dict[str, Any]:
    headers: dict[str, Any] = {}
    if not isinstance(if_match, Unset):
        headers["If-Match"] = if_match

    _kwargs: dict[str, Any] = {
        "method": RequestMethod.PATCH,
        "return_raw_response": True,
        "path": "/projects/{project_id}/simulation-scenarios/{scenario_id}/runs/{run_id}/sessions/{session_id}/state/collections/{collection}/documents/{key}".format(
            project_id=project_id,
            scenario_id=scenario_id,
            run_id=run_id,
            session_id=session_id,
            collection=collection,
            key=key,
        ),
    }

    _kwargs["json"] = body.to_dict()

    headers["Content-Type"] = "application/merge-patch+json"

    headers["Splunk-AO-SDK"] = get_sdk_header()

    _kwargs["content_headers"] = headers
    return _kwargs


def _parse_response(
    *, client: ApiClient, response: httpx.Response
) -> Any | HTTPValidationError | SimulationSessionDocumentResponse:
    if response.status_code == 200:
        response_200 = SimulationSessionDocumentResponse.from_dict(response.json())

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
) -> Response[Any | HTTPValidationError | SimulationSessionDocumentResponse]:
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
    key: str,
    *,
    client: ApiClient,
    body: PatchSimulationSessionDocumentPatch,
    if_match: None | str | Unset = UNSET,
) -> Response[Any | HTTPValidationError | SimulationSessionDocumentResponse]:
    """Patch Simulation Session Document

     Update a document of the session's state with a JSON Merge Patch (RFC 7396).

    A null member deletes the name. An object member merges into the old value. Any other member, an
    array too, replaces
    the old value.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        key (str):
        if_match (None | str | Unset): The version that the write expects, as the `ETag` value,
            such as `"3"`, or `*` for any existing document. A bare version, such as `3`, counts as
            its `ETag` value. A write to another version gets 412.
        body (PatchSimulationSessionDocumentPatch): A JSON Merge Patch (RFC 7396) object.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | HTTPValidationError | SimulationSessionDocumentResponse]
    """

    kwargs = _get_kwargs(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        key=key,
        body=body,
        if_match=if_match,
    )

    response = client.request(**kwargs)

    return _build_response(client=client, response=response)


def sync(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    key: str,
    *,
    client: ApiClient,
    body: PatchSimulationSessionDocumentPatch,
    if_match: None | str | Unset = UNSET,
) -> Optional[Any | HTTPValidationError | SimulationSessionDocumentResponse]:
    """Patch Simulation Session Document

     Update a document of the session's state with a JSON Merge Patch (RFC 7396).

    A null member deletes the name. An object member merges into the old value. Any other member, an
    array too, replaces
    the old value.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        key (str):
        if_match (None | str | Unset): The version that the write expects, as the `ETag` value,
            such as `"3"`, or `*` for any existing document. A bare version, such as `3`, counts as
            its `ETag` value. A write to another version gets 412.
        body (PatchSimulationSessionDocumentPatch): A JSON Merge Patch (RFC 7396) object.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | HTTPValidationError | SimulationSessionDocumentResponse
    """

    return sync_detailed(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        key=key,
        client=client,
        body=body,
        if_match=if_match,
    ).parsed


async def asyncio_detailed(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    key: str,
    *,
    client: ApiClient,
    body: PatchSimulationSessionDocumentPatch,
    if_match: None | str | Unset = UNSET,
) -> Response[Any | HTTPValidationError | SimulationSessionDocumentResponse]:
    """Patch Simulation Session Document

     Update a document of the session's state with a JSON Merge Patch (RFC 7396).

    A null member deletes the name. An object member merges into the old value. Any other member, an
    array too, replaces
    the old value.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        key (str):
        if_match (None | str | Unset): The version that the write expects, as the `ETag` value,
            such as `"3"`, or `*` for any existing document. A bare version, such as `3`, counts as
            its `ETag` value. A write to another version gets 412.
        body (PatchSimulationSessionDocumentPatch): A JSON Merge Patch (RFC 7396) object.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Any | HTTPValidationError | SimulationSessionDocumentResponse]
    """

    kwargs = _get_kwargs(
        project_id=project_id,
        scenario_id=scenario_id,
        run_id=run_id,
        session_id=session_id,
        collection=collection,
        key=key,
        body=body,
        if_match=if_match,
    )

    response = await client.arequest(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    project_id: str,
    scenario_id: str,
    run_id: UUID,
    session_id: UUID,
    collection: str,
    key: str,
    *,
    client: ApiClient,
    body: PatchSimulationSessionDocumentPatch,
    if_match: None | str | Unset = UNSET,
) -> Optional[Any | HTTPValidationError | SimulationSessionDocumentResponse]:
    """Patch Simulation Session Document

     Update a document of the session's state with a JSON Merge Patch (RFC 7396).

    A null member deletes the name. An object member merges into the old value. Any other member, an
    array too, replaces
    the old value.

    Args:
        project_id (str):
        scenario_id (str):
        run_id (UUID):
        session_id (UUID):
        collection (str):
        key (str):
        if_match (None | str | Unset): The version that the write expects, as the `ETag` value,
            such as `"3"`, or `*` for any existing document. A bare version, such as `3`, counts as
            its `ETag` value. A write to another version gets 412.
        body (PatchSimulationSessionDocumentPatch): A JSON Merge Patch (RFC 7396) object.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Any | HTTPValidationError | SimulationSessionDocumentResponse
    """

    return (
        await asyncio_detailed(
            project_id=project_id,
            scenario_id=scenario_id,
            run_id=run_id,
            session_id=session_id,
            collection=collection,
            key=key,
            client=client,
            body=body,
            if_match=if_match,
        )
    ).parsed
