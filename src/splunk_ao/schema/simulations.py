"""Public models returned and accepted by :mod:`splunk_ao.simulations`."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StrictBool, StrictFloat, StrictInt, StrictStr

from splunk_ao.schema.message import Message

__all__ = [
    "GeneratedMessage",
    "SimulationRun",
    "SimulationRunStartedVia",
    "SimulationSession",
    "SimulationSessionDocument",
    "SimulationSessionDocumentPage",
    "SimulationToolCallBooleanResult",
    "SimulationToolCallNumberResult",
    "SimulationToolCallObjectResult",
    "SimulationToolCallResult",
    "SimulationToolCallStringResult",
]


class SimulationRunStartedVia(StrEnum):
    """Where a simulation run was started from."""

    LOCAL = "local"
    CI = "ci"


class SimulationRun(BaseModel):
    """A started simulation run of one scenario.

    Pass it to :func:`splunk_ao.simulations.start_session` to start one session per actor brief. Pass it to
    :func:`splunk_ao.simulations.end_run` to end the run and each active session of the run.

    Attributes
    ----------
    project_id : UUID
        The project that holds the scenario.
    scenario_id : UUID
        The scenario that the run executes.
    simulation_run_id : UUID
        The run.
    actor_brief_count : int
        The number of actor briefs in the scenario snapshot that the run executes.
    project_name : str
        The project's name.
    scenario_name : str
        The scenario name in the run's snapshot.
    agent_stream_id : UUID
        The scenario's agent stream.
    agent_stream_name : str
        The name of the agent stream when the run started.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: UUID
    scenario_id: UUID
    simulation_run_id: UUID
    actor_brief_count: Annotated[StrictInt, Field(ge=0)]
    project_name: StrictStr
    scenario_name: StrictStr
    agent_stream_id: UUID
    agent_stream_name: StrictStr


class SimulationSession(BaseModel):
    """A started simulation session: one conversation of a simulation run.

    Pass it to :func:`splunk_ao.simulations.generate_message` and
    :func:`splunk_ao.simulations.simulate_tool_call`, and to the state functions, such as
    :func:`splunk_ao.simulations.get_state_document`. Pass it to :func:`splunk_ao.simulations.end_session` when the
    session is complete.

    Attributes
    ----------
    project_id : UUID
        The project that holds the scenario.
    scenario_id : UUID
        The scenario that the run executes.
    simulation_run_id : UUID
        The run that the session belongs to.
    simulation_session_id : UUID
        The session. Use it as the agent's ``gen_ai.conversation.id``.
    project_name : str
        The project's name when the run started.
    scenario_name : str
        The scenario name in the run's snapshot.
    agent_stream_id : UUID
        The scenario's agent stream.
    agent_stream_name : str
        The name of the agent stream when the run started.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: UUID
    scenario_id: UUID
    simulation_run_id: UUID
    simulation_session_id: UUID
    project_name: StrictStr
    scenario_name: StrictStr
    agent_stream_id: UUID
    agent_stream_name: StrictStr


class GeneratedMessage(BaseModel):
    """The simulated actor's next message.

    Attributes
    ----------
    message : Message
        The actor's message. Append it to the conversation before the next call.
    conversation_ended : bool
        ``True`` when the conversation has ended. Stop the session loop after this message. If ``message`` has
        content, it is the actor's last message, and the agent answers it. If ``message`` is empty, the conversation
        used its last turn, so do not send it to the agent.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    message: Message
    conversation_ended: StrictBool


class SimulationSessionDocument(BaseModel):
    """One document of a simulation session's state.

    The session's tools read and write the state. The state holds JSON objects in named collections, and each document
    has a key in its collection.

    Attributes
    ----------
    collection : str
        The collection that holds the document.
    key : str
        The document's key in the collection.
    value : dict[str, JsonValue]
        The document's value, a JSON object.
    version : int
        The document's version. Each write gives the document a higher version than any document of the session had
        before, so the versions of a document are not consecutive. Pass it as ``if_version`` to write the document only
        while it has this version.
    created_at : datetime
        When the document was created.
    updated_at : datetime
        When the document was last written.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    collection: StrictStr
    key: StrictStr
    value: dict[str, JsonValue]
    version: Annotated[StrictInt, Field(ge=1)]
    created_at: datetime
    updated_at: datetime


class SimulationSessionDocumentPage(BaseModel):
    """One page of the documents of a state collection, in key order.

    Attributes
    ----------
    documents : list[SimulationSessionDocument]
        The documents of the page. A page holds at most ``limit`` documents and at most 1 MiB.
    next_starting_after : str or None
        Pass it as ``starting_after`` to get the next page. ``None`` on the last page.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    documents: list[SimulationSessionDocument]
    next_starting_after: StrictStr | None


class SimulationToolCallStringResult(BaseModel):
    """A simulated tool output of type string. A tool that returns lines of text returns one multi-line string."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    return_type: Literal["string"]
    return_value: StrictStr


class SimulationToolCallBooleanResult(BaseModel):
    """A simulated tool output of type boolean."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    return_type: Literal["boolean"]
    return_value: StrictBool


class SimulationToolCallNumberResult(BaseModel):
    """A simulated tool output of type number. The value is a finite ``int`` or ``float``."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    return_type: Literal["number"]
    return_value: StrictInt | Annotated[StrictFloat, Field(allow_inf_nan=False)]


class SimulationToolCallObjectResult(BaseModel):
    """A simulated tool output of type object (a JSON object)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    return_type: Literal["object"]
    return_value: dict[str, JsonValue]


SimulationToolCallResult = Annotated[
    SimulationToolCallStringResult
    | SimulationToolCallBooleanResult
    | SimulationToolCallNumberResult
    | SimulationToolCallObjectResult,
    Field(discriminator="return_type"),
]
"""The simulated output of a tool call. ``return_type`` names the type of ``return_value``."""
