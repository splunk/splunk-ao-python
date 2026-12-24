from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.simulation_run_started_via import SimulationRunStartedVia
from ..models.simulation_run_status import SimulationRunStatus
from ..models.simulation_run_verdict import SimulationRunVerdict
from ..types import UNSET, Unset

T = TypeVar("T", bound="SimulationRunListItem")


@_attrs_define
class SimulationRunListItem:
    """One run of a scenario, with the fields that the Runs tables and the scenario's bar chart show.

    Attributes:
        id (str):
        number (int): The run's number in its scenario. Runs of two scenarios can have the same number.
        scenario_id (str):
        scenario_name (str): The scenario's current name.
        scenario_edited_since (bool):
        agent_name (str):
        status (SimulationRunStatus):
        sessions_total (int): The number of actor briefs in the run's snapshot. The run's sessions play these briefs in
            turn, so a run can store more sessions than this.
        sessions_ended (int): The number of the run's stored sessions that have ended.
        evaluators_graded (int):
        started_at (datetime.datetime):
        started_via (SimulationRunStartedVia):
        agent_version (None | str | Unset):
        verdict (None | SimulationRunVerdict | Unset):
        evaluators_passed (int | None | Unset):
        pass_rate (float | None | Unset):
        ended_at (datetime.datetime | None | Unset): When the run ended. Null while it is running.
    """

    id: str
    number: int
    scenario_id: str
    scenario_name: str
    scenario_edited_since: bool
    agent_name: str
    status: SimulationRunStatus
    sessions_total: int
    sessions_ended: int
    evaluators_graded: int
    started_at: datetime.datetime
    started_via: SimulationRunStartedVia
    agent_version: None | str | Unset = UNSET
    verdict: None | SimulationRunVerdict | Unset = UNSET
    evaluators_passed: int | None | Unset = UNSET
    pass_rate: float | None | Unset = UNSET
    ended_at: datetime.datetime | None | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        id = self.id

        number = self.number

        scenario_id = self.scenario_id

        scenario_name = self.scenario_name

        scenario_edited_since = self.scenario_edited_since

        agent_name = self.agent_name

        status = self.status.value

        sessions_total = self.sessions_total

        sessions_ended = self.sessions_ended

        evaluators_graded = self.evaluators_graded

        started_at = self.started_at.isoformat()

        started_via = self.started_via.value

        agent_version: None | str | Unset
        if isinstance(self.agent_version, Unset):
            agent_version = UNSET
        else:
            agent_version = self.agent_version

        verdict: None | str | Unset
        if isinstance(self.verdict, Unset):
            verdict = UNSET
        elif isinstance(self.verdict, SimulationRunVerdict):
            verdict = self.verdict.value
        else:
            verdict = self.verdict

        evaluators_passed: int | None | Unset
        if isinstance(self.evaluators_passed, Unset):
            evaluators_passed = UNSET
        else:
            evaluators_passed = self.evaluators_passed

        pass_rate: float | None | Unset
        if isinstance(self.pass_rate, Unset):
            pass_rate = UNSET
        else:
            pass_rate = self.pass_rate

        ended_at: None | str | Unset
        if isinstance(self.ended_at, Unset):
            ended_at = UNSET
        elif isinstance(self.ended_at, datetime.datetime):
            ended_at = self.ended_at.isoformat()
        else:
            ended_at = self.ended_at

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "number": number,
                "scenario_id": scenario_id,
                "scenario_name": scenario_name,
                "scenario_edited_since": scenario_edited_since,
                "agent_name": agent_name,
                "status": status,
                "sessions_total": sessions_total,
                "sessions_ended": sessions_ended,
                "evaluators_graded": evaluators_graded,
                "started_at": started_at,
                "started_via": started_via,
            }
        )
        if agent_version is not UNSET:
            field_dict["agent_version"] = agent_version
        if verdict is not UNSET:
            field_dict["verdict"] = verdict
        if evaluators_passed is not UNSET:
            field_dict["evaluators_passed"] = evaluators_passed
        if pass_rate is not UNSET:
            field_dict["pass_rate"] = pass_rate
        if ended_at is not UNSET:
            field_dict["ended_at"] = ended_at

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        number = d.pop("number")

        scenario_id = d.pop("scenario_id")

        scenario_name = d.pop("scenario_name")

        scenario_edited_since = d.pop("scenario_edited_since")

        agent_name = d.pop("agent_name")

        status = SimulationRunStatus(d.pop("status"))

        sessions_total = d.pop("sessions_total")

        sessions_ended = d.pop("sessions_ended")

        evaluators_graded = d.pop("evaluators_graded")

        started_at = datetime.datetime.fromisoformat(d.pop("started_at"))

        started_via = SimulationRunStartedVia(d.pop("started_via"))

        def _parse_agent_version(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_version = _parse_agent_version(d.pop("agent_version", UNSET))

        def _parse_verdict(data: object) -> None | SimulationRunVerdict | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                verdict_type_0 = SimulationRunVerdict(data)

                return verdict_type_0
            except:  # noqa: E722
                pass
            return cast(None | SimulationRunVerdict | Unset, data)

        verdict = _parse_verdict(d.pop("verdict", UNSET))

        def _parse_evaluators_passed(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        evaluators_passed = _parse_evaluators_passed(d.pop("evaluators_passed", UNSET))

        def _parse_pass_rate(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        pass_rate = _parse_pass_rate(d.pop("pass_rate", UNSET))

        def _parse_ended_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                ended_at_type_0 = datetime.datetime.fromisoformat(data)

                return ended_at_type_0
            except:  # noqa: E722
                pass
            return cast(datetime.datetime | None | Unset, data)

        ended_at = _parse_ended_at(d.pop("ended_at", UNSET))

        simulation_run_list_item = cls(
            id=id,
            number=number,
            scenario_id=scenario_id,
            scenario_name=scenario_name,
            scenario_edited_since=scenario_edited_since,
            agent_name=agent_name,
            status=status,
            sessions_total=sessions_total,
            sessions_ended=sessions_ended,
            evaluators_graded=evaluators_graded,
            started_at=started_at,
            started_via=started_via,
            agent_version=agent_version,
            verdict=verdict,
            evaluators_passed=evaluators_passed,
            pass_rate=pass_rate,
            ended_at=ended_at,
        )

        simulation_run_list_item.additional_properties = d
        return simulation_run_list_item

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
