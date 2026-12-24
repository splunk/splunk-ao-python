from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define

from ..models.simulation_run_started_via import SimulationRunStartedVia
from ..types import UNSET, Unset

T = TypeVar("T", bound="SimulationRunStartRequest")


@_attrs_define
class SimulationRunStartRequest:
    """Start body. Every field is optional.

    Attributes:
        agent_version (None | str | Unset):
        started_via (SimulationRunStartedVia | Unset):
    """

    agent_version: None | str | Unset = UNSET
    started_via: SimulationRunStartedVia | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        agent_version: None | str | Unset
        if isinstance(self.agent_version, Unset):
            agent_version = UNSET
        else:
            agent_version = self.agent_version

        started_via: str | Unset = UNSET
        if not isinstance(self.started_via, Unset):
            started_via = self.started_via.value

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if agent_version is not UNSET:
            field_dict["agent_version"] = agent_version
        if started_via is not UNSET:
            field_dict["started_via"] = started_via

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)

        def _parse_agent_version(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_version = _parse_agent_version(d.pop("agent_version", UNSET))

        _started_via = d.pop("started_via", UNSET)
        started_via: SimulationRunStartedVia | Unset
        if isinstance(_started_via, Unset):
            started_via = UNSET
        else:
            started_via = SimulationRunStartedVia(_started_via)

        simulation_run_start_request = cls(agent_version=agent_version, started_via=started_via)

        return simulation_run_start_request
