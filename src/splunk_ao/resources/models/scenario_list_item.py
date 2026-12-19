from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.scenario_origin import ScenarioOrigin
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.scenario_actor_mix_entry import ScenarioActorMixEntry
    from ..models.scenario_evaluation_item import ScenarioEvaluationItem
    from ..models.scenario_fact import ScenarioFact
    from ..models.scenario_goal import ScenarioGoal
    from ..models.scenario_limits import ScenarioLimits
    from ..models.scenario_model_config import ScenarioModelConfig
    from ..models.scenario_run_list_item import ScenarioRunListItem
    from ..models.scenario_simulated_tool import ScenarioSimulatedTool
    from ..models.user_info import UserInfo


T = TypeVar("T", bound="ScenarioListItem")


@_attrs_define
class ScenarioListItem:
    """A scenario in the list, with a summary of its briefs and its runs.

    Attributes:
        id (str):
        project_id (str):
        agent_stream_id (str):
        agent_stream_name (str):
        name (str):
        purpose (str):
        origin (ScenarioOrigin):
        agent_name (str):
        model (ScenarioModelConfig): The model that plays the actors and the simulated tools.
        limits (ScenarioLimits): Bounds on each simulated session.
        content_hash (str):
        created_at (datetime.datetime):
        updated_at (datetime.datetime):
        brief_count (int): The number of the scenario's actor briefs that are not archived. A new run plays these.
        run_count (int): The number of the scenario's simulation runs.
        last_run (None | ScenarioRunListItem): The scenario's run with the highest number. Null when the scenario has no
            runs.
        agent_description (None | str | Unset):
        agent_intent_id (None | str | Unset):
        user_context (None | str | Unset):
        goals (list[ScenarioGoal] | Unset):
        actor_mix (list[ScenarioActorMixEntry] | Unset):
        facts (list[ScenarioFact] | Unset):
        tools (list[ScenarioSimulatedTool] | Unset):
        evaluation_items (list[ScenarioEvaluationItem] | Unset):
        briefs_content_hash (None | str | Unset): The hash of the scenario snapshot that the last recorded brief
            generation run used. Null until a run records one. It is a snapshot hash, so do not compare it with
            content_hash.
        created_by (None | str | Unset):
        created_by_user (None | Unset | UserInfo):
        updated_by (None | str | Unset):
        updated_by_user (None | Unset | UserInfo):
    """

    id: str
    project_id: str
    agent_stream_id: str
    agent_stream_name: str
    name: str
    purpose: str
    origin: ScenarioOrigin
    agent_name: str
    model: ScenarioModelConfig
    limits: ScenarioLimits
    content_hash: str
    created_at: datetime.datetime
    updated_at: datetime.datetime
    brief_count: int
    run_count: int
    last_run: None | ScenarioRunListItem
    agent_description: None | str | Unset = UNSET
    agent_intent_id: None | str | Unset = UNSET
    user_context: None | str | Unset = UNSET
    goals: list[ScenarioGoal] | Unset = UNSET
    actor_mix: list[ScenarioActorMixEntry] | Unset = UNSET
    facts: list[ScenarioFact] | Unset = UNSET
    tools: list[ScenarioSimulatedTool] | Unset = UNSET
    evaluation_items: list[ScenarioEvaluationItem] | Unset = UNSET
    briefs_content_hash: None | str | Unset = UNSET
    created_by: None | str | Unset = UNSET
    created_by_user: None | Unset | UserInfo = UNSET
    updated_by: None | str | Unset = UNSET
    updated_by_user: None | Unset | UserInfo = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.scenario_run_list_item import ScenarioRunListItem
        from ..models.user_info import UserInfo

        id = self.id

        project_id = self.project_id

        agent_stream_id = self.agent_stream_id

        agent_stream_name = self.agent_stream_name

        name = self.name

        purpose = self.purpose

        origin = self.origin.value

        agent_name = self.agent_name

        model = self.model.to_dict()

        limits = self.limits.to_dict()

        content_hash = self.content_hash

        created_at = self.created_at.isoformat()

        updated_at = self.updated_at.isoformat()

        brief_count = self.brief_count

        run_count = self.run_count

        last_run: dict[str, Any] | None
        if isinstance(self.last_run, ScenarioRunListItem):
            last_run = self.last_run.to_dict()
        else:
            last_run = self.last_run

        agent_description: None | str | Unset
        if isinstance(self.agent_description, Unset):
            agent_description = UNSET
        else:
            agent_description = self.agent_description

        agent_intent_id: None | str | Unset
        if isinstance(self.agent_intent_id, Unset):
            agent_intent_id = UNSET
        else:
            agent_intent_id = self.agent_intent_id

        user_context: None | str | Unset
        if isinstance(self.user_context, Unset):
            user_context = UNSET
        else:
            user_context = self.user_context

        goals: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.goals, Unset):
            goals = []
            for goals_item_data in self.goals:
                goals_item = goals_item_data.to_dict()
                goals.append(goals_item)

        actor_mix: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.actor_mix, Unset):
            actor_mix = []
            for actor_mix_item_data in self.actor_mix:
                actor_mix_item = actor_mix_item_data.to_dict()
                actor_mix.append(actor_mix_item)

        facts: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.facts, Unset):
            facts = []
            for facts_item_data in self.facts:
                facts_item = facts_item_data.to_dict()
                facts.append(facts_item)

        tools: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.tools, Unset):
            tools = []
            for tools_item_data in self.tools:
                tools_item = tools_item_data.to_dict()
                tools.append(tools_item)

        evaluation_items: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.evaluation_items, Unset):
            evaluation_items = []
            for evaluation_items_item_data in self.evaluation_items:
                evaluation_items_item = evaluation_items_item_data.to_dict()
                evaluation_items.append(evaluation_items_item)

        briefs_content_hash: None | str | Unset
        if isinstance(self.briefs_content_hash, Unset):
            briefs_content_hash = UNSET
        else:
            briefs_content_hash = self.briefs_content_hash

        created_by: None | str | Unset
        if isinstance(self.created_by, Unset):
            created_by = UNSET
        else:
            created_by = self.created_by

        created_by_user: dict[str, Any] | None | Unset
        if isinstance(self.created_by_user, Unset):
            created_by_user = UNSET
        elif isinstance(self.created_by_user, UserInfo):
            created_by_user = self.created_by_user.to_dict()
        else:
            created_by_user = self.created_by_user

        updated_by: None | str | Unset
        if isinstance(self.updated_by, Unset):
            updated_by = UNSET
        else:
            updated_by = self.updated_by

        updated_by_user: dict[str, Any] | None | Unset
        if isinstance(self.updated_by_user, Unset):
            updated_by_user = UNSET
        elif isinstance(self.updated_by_user, UserInfo):
            updated_by_user = self.updated_by_user.to_dict()
        else:
            updated_by_user = self.updated_by_user

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "id": id,
                "project_id": project_id,
                "agent_stream_id": agent_stream_id,
                "agent_stream_name": agent_stream_name,
                "name": name,
                "purpose": purpose,
                "origin": origin,
                "agent_name": agent_name,
                "model": model,
                "limits": limits,
                "content_hash": content_hash,
                "created_at": created_at,
                "updated_at": updated_at,
                "brief_count": brief_count,
                "run_count": run_count,
                "last_run": last_run,
            }
        )
        if agent_description is not UNSET:
            field_dict["agent_description"] = agent_description
        if agent_intent_id is not UNSET:
            field_dict["agent_intent_id"] = agent_intent_id
        if user_context is not UNSET:
            field_dict["user_context"] = user_context
        if goals is not UNSET:
            field_dict["goals"] = goals
        if actor_mix is not UNSET:
            field_dict["actor_mix"] = actor_mix
        if facts is not UNSET:
            field_dict["facts"] = facts
        if tools is not UNSET:
            field_dict["tools"] = tools
        if evaluation_items is not UNSET:
            field_dict["evaluation_items"] = evaluation_items
        if briefs_content_hash is not UNSET:
            field_dict["briefs_content_hash"] = briefs_content_hash
        if created_by is not UNSET:
            field_dict["created_by"] = created_by
        if created_by_user is not UNSET:
            field_dict["created_by_user"] = created_by_user
        if updated_by is not UNSET:
            field_dict["updated_by"] = updated_by
        if updated_by_user is not UNSET:
            field_dict["updated_by_user"] = updated_by_user

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.scenario_actor_mix_entry import ScenarioActorMixEntry
        from ..models.scenario_evaluation_item import ScenarioEvaluationItem
        from ..models.scenario_fact import ScenarioFact
        from ..models.scenario_goal import ScenarioGoal
        from ..models.scenario_limits import ScenarioLimits
        from ..models.scenario_model_config import ScenarioModelConfig
        from ..models.scenario_run_list_item import ScenarioRunListItem
        from ..models.scenario_simulated_tool import ScenarioSimulatedTool
        from ..models.user_info import UserInfo

        d = dict(src_dict)
        id = d.pop("id")

        project_id = d.pop("project_id")

        agent_stream_id = d.pop("agent_stream_id")

        agent_stream_name = d.pop("agent_stream_name")

        name = d.pop("name")

        purpose = d.pop("purpose")

        origin = ScenarioOrigin(d.pop("origin"))

        agent_name = d.pop("agent_name")

        model = ScenarioModelConfig.from_dict(d.pop("model"))

        limits = ScenarioLimits.from_dict(d.pop("limits"))

        content_hash = d.pop("content_hash")

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updated_at"))

        brief_count = d.pop("brief_count")

        run_count = d.pop("run_count")

        def _parse_last_run(data: object) -> None | ScenarioRunListItem:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                last_run_type_0 = ScenarioRunListItem.from_dict(data)

                return last_run_type_0
            except:  # noqa: E722
                pass
            return cast(None | ScenarioRunListItem, data)

        last_run = _parse_last_run(d.pop("last_run"))

        def _parse_agent_description(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_description = _parse_agent_description(d.pop("agent_description", UNSET))

        def _parse_agent_intent_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_intent_id = _parse_agent_intent_id(d.pop("agent_intent_id", UNSET))

        def _parse_user_context(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        user_context = _parse_user_context(d.pop("user_context", UNSET))

        _goals = d.pop("goals", UNSET)
        goals: list[ScenarioGoal] | Unset = UNSET
        if _goals is not UNSET:
            goals = []
            for goals_item_data in _goals:
                goals_item = ScenarioGoal.from_dict(goals_item_data)

                goals.append(goals_item)

        _actor_mix = d.pop("actor_mix", UNSET)
        actor_mix: list[ScenarioActorMixEntry] | Unset = UNSET
        if _actor_mix is not UNSET:
            actor_mix = []
            for actor_mix_item_data in _actor_mix:
                actor_mix_item = ScenarioActorMixEntry.from_dict(actor_mix_item_data)

                actor_mix.append(actor_mix_item)

        _facts = d.pop("facts", UNSET)
        facts: list[ScenarioFact] | Unset = UNSET
        if _facts is not UNSET:
            facts = []
            for facts_item_data in _facts:
                facts_item = ScenarioFact.from_dict(facts_item_data)

                facts.append(facts_item)

        _tools = d.pop("tools", UNSET)
        tools: list[ScenarioSimulatedTool] | Unset = UNSET
        if _tools is not UNSET:
            tools = []
            for tools_item_data in _tools:
                tools_item = ScenarioSimulatedTool.from_dict(tools_item_data)

                tools.append(tools_item)

        _evaluation_items = d.pop("evaluation_items", UNSET)
        evaluation_items: list[ScenarioEvaluationItem] | Unset = UNSET
        if _evaluation_items is not UNSET:
            evaluation_items = []
            for evaluation_items_item_data in _evaluation_items:
                evaluation_items_item = ScenarioEvaluationItem.from_dict(evaluation_items_item_data)

                evaluation_items.append(evaluation_items_item)

        def _parse_briefs_content_hash(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        briefs_content_hash = _parse_briefs_content_hash(d.pop("briefs_content_hash", UNSET))

        def _parse_created_by(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        created_by = _parse_created_by(d.pop("created_by", UNSET))

        def _parse_created_by_user(data: object) -> None | Unset | UserInfo:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                created_by_user_type_0 = UserInfo.from_dict(data)

                return created_by_user_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UserInfo, data)

        created_by_user = _parse_created_by_user(d.pop("created_by_user", UNSET))

        def _parse_updated_by(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        updated_by = _parse_updated_by(d.pop("updated_by", UNSET))

        def _parse_updated_by_user(data: object) -> None | Unset | UserInfo:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                updated_by_user_type_0 = UserInfo.from_dict(data)

                return updated_by_user_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UserInfo, data)

        updated_by_user = _parse_updated_by_user(d.pop("updated_by_user", UNSET))

        scenario_list_item = cls(
            id=id,
            project_id=project_id,
            agent_stream_id=agent_stream_id,
            agent_stream_name=agent_stream_name,
            name=name,
            purpose=purpose,
            origin=origin,
            agent_name=agent_name,
            model=model,
            limits=limits,
            content_hash=content_hash,
            created_at=created_at,
            updated_at=updated_at,
            brief_count=brief_count,
            run_count=run_count,
            last_run=last_run,
            agent_description=agent_description,
            agent_intent_id=agent_intent_id,
            user_context=user_context,
            goals=goals,
            actor_mix=actor_mix,
            facts=facts,
            tools=tools,
            evaluation_items=evaluation_items,
            briefs_content_hash=briefs_content_hash,
            created_by=created_by,
            created_by_user=created_by_user,
            updated_by=updated_by,
            updated_by_user=updated_by_user,
        )

        scenario_list_item.additional_properties = d
        return scenario_list_item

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
