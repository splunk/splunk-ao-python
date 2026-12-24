from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.simulation_run_status import SimulationRunStatus

T = TypeVar("T", bound="SimulationRunEndResponse")


@_attrs_define
class SimulationRunEndResponse:
    """The run's state after an end request.

    Attributes:
        id (str):
        status (SimulationRunStatus):
        ended_at (datetime.datetime): When the run ended. A repeated end returns the time of the first end.
        sessions_ended (int): The number of the run's stored sessions that have ended.
    """

    id: str
    status: SimulationRunStatus
    ended_at: datetime.datetime
    sessions_ended: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        status = self.status.value

        ended_at = self.ended_at.isoformat()

        sessions_ended = self.sessions_ended

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({"id": id, "status": status, "ended_at": ended_at, "sessions_ended": sessions_ended})

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        status = SimulationRunStatus(d.pop("status"))

        ended_at = datetime.datetime.fromisoformat(d.pop("ended_at"))

        sessions_ended = d.pop("sessions_ended")

        simulation_run_end_response = cls(id=id, status=status, ended_at=ended_at, sessions_ended=sessions_ended)

        simulation_run_end_response.additional_properties = d
        return simulation_run_end_response

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
