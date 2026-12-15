from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="ScenarioRunStartResponse")


@_attrs_define
class ScenarioRunStartResponse:
    """
    Attributes:
        simulation_run_id (str):
        actor_brief_count (int):
        project_id (str):
        project_name (str):
        scenario_id (str):
        scenario_name (str):
        agent_stream_id (str):
        agent_stream_name (str):
    """

    simulation_run_id: str
    actor_brief_count: int
    project_id: str
    project_name: str
    scenario_id: str
    scenario_name: str
    agent_stream_id: str
    agent_stream_name: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        simulation_run_id = self.simulation_run_id

        actor_brief_count = self.actor_brief_count

        project_id = self.project_id

        project_name = self.project_name

        scenario_id = self.scenario_id

        scenario_name = self.scenario_name

        agent_stream_id = self.agent_stream_id

        agent_stream_name = self.agent_stream_name

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "simulation_run_id": simulation_run_id,
                "actor_brief_count": actor_brief_count,
                "project_id": project_id,
                "project_name": project_name,
                "scenario_id": scenario_id,
                "scenario_name": scenario_name,
                "agent_stream_id": agent_stream_id,
                "agent_stream_name": agent_stream_name,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        simulation_run_id = d.pop("simulation_run_id")

        actor_brief_count = d.pop("actor_brief_count")

        project_id = d.pop("project_id")

        project_name = d.pop("project_name")

        scenario_id = d.pop("scenario_id")

        scenario_name = d.pop("scenario_name")

        agent_stream_id = d.pop("agent_stream_id")

        agent_stream_name = d.pop("agent_stream_name")

        scenario_run_start_response = cls(
            simulation_run_id=simulation_run_id,
            actor_brief_count=actor_brief_count,
            project_id=project_id,
            project_name=project_name,
            scenario_id=scenario_id,
            scenario_name=scenario_name,
            agent_stream_id=agent_stream_id,
            agent_stream_name=agent_stream_name,
        )

        scenario_run_start_response.additional_properties = d
        return scenario_run_start_response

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
