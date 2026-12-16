from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.scenario_agent_name_filter import ScenarioAgentNameFilter
    from ..models.scenario_created_at_sort import ScenarioCreatedAtSort
    from ..models.scenario_name_filter import ScenarioNameFilter
    from ..models.scenario_name_sort import ScenarioNameSort
    from ..models.scenario_origin_filter import ScenarioOriginFilter
    from ..models.scenario_updated_at_sort import ScenarioUpdatedAtSort


T = TypeVar("T", bound="ListScenarioParams")


@_attrs_define
class ListScenarioParams:
    """List body. All filters must match. Pagination comes from the query string.

    Attributes:
        filters (list[ScenarioAgentNameFilter | ScenarioNameFilter | ScenarioOriginFilter] | Unset):
        sort (None | ScenarioCreatedAtSort | ScenarioNameSort | ScenarioUpdatedAtSort | Unset):
    """

    filters: list[ScenarioAgentNameFilter | ScenarioNameFilter | ScenarioOriginFilter] | Unset = UNSET
    sort: None | ScenarioCreatedAtSort | ScenarioNameSort | ScenarioUpdatedAtSort | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.scenario_agent_name_filter import ScenarioAgentNameFilter
        from ..models.scenario_created_at_sort import ScenarioCreatedAtSort
        from ..models.scenario_name_filter import ScenarioNameFilter
        from ..models.scenario_name_sort import ScenarioNameSort
        from ..models.scenario_updated_at_sort import ScenarioUpdatedAtSort

        filters: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.filters, Unset):
            filters = []
            for filters_item_data in self.filters:
                filters_item: dict[str, Any]
                if isinstance(filters_item_data, ScenarioNameFilter):
                    filters_item = filters_item_data.to_dict()
                elif isinstance(filters_item_data, ScenarioAgentNameFilter):
                    filters_item = filters_item_data.to_dict()
                else:
                    filters_item = filters_item_data.to_dict()

                filters.append(filters_item)

        sort: dict[str, Any] | None | Unset
        if isinstance(self.sort, Unset):
            sort = UNSET
        elif isinstance(self.sort, ScenarioNameSort):
            sort = self.sort.to_dict()
        elif isinstance(self.sort, ScenarioCreatedAtSort):
            sort = self.sort.to_dict()
        elif isinstance(self.sort, ScenarioUpdatedAtSort):
            sort = self.sort.to_dict()
        else:
            sort = self.sort

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if filters is not UNSET:
            field_dict["filters"] = filters
        if sort is not UNSET:
            field_dict["sort"] = sort

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.scenario_agent_name_filter import ScenarioAgentNameFilter
        from ..models.scenario_created_at_sort import ScenarioCreatedAtSort
        from ..models.scenario_name_filter import ScenarioNameFilter
        from ..models.scenario_name_sort import ScenarioNameSort
        from ..models.scenario_origin_filter import ScenarioOriginFilter
        from ..models.scenario_updated_at_sort import ScenarioUpdatedAtSort

        d = dict(src_dict)
        _filters = d.pop("filters", UNSET)
        filters: list[ScenarioAgentNameFilter | ScenarioNameFilter | ScenarioOriginFilter] | Unset = UNSET
        if _filters is not UNSET:
            filters = []
            for filters_item_data in _filters:

                def _parse_filters_item(
                    data: object,
                ) -> ScenarioAgentNameFilter | ScenarioNameFilter | ScenarioOriginFilter:
                    try:
                        if not isinstance(data, dict):
                            raise TypeError()
                        filters_item_type_0 = ScenarioNameFilter.from_dict(data)

                        return filters_item_type_0
                    except:  # noqa: E722
                        pass
                    try:
                        if not isinstance(data, dict):
                            raise TypeError()
                        filters_item_type_1 = ScenarioAgentNameFilter.from_dict(data)

                        return filters_item_type_1
                    except:  # noqa: E722
                        pass
                    if not isinstance(data, dict):
                        raise TypeError()
                    filters_item_type_2 = ScenarioOriginFilter.from_dict(data)

                    return filters_item_type_2

                filters_item = _parse_filters_item(filters_item_data)

                filters.append(filters_item)

        def _parse_sort(
            data: object,
        ) -> None | ScenarioCreatedAtSort | ScenarioNameSort | ScenarioUpdatedAtSort | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                sort_type_0_type_0 = ScenarioNameSort.from_dict(data)

                return sort_type_0_type_0
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                sort_type_0_type_1 = ScenarioCreatedAtSort.from_dict(data)

                return sort_type_0_type_1
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                sort_type_0_type_2 = ScenarioUpdatedAtSort.from_dict(data)

                return sort_type_0_type_2
            except:  # noqa: E722
                pass
            return cast(None | ScenarioCreatedAtSort | ScenarioNameSort | ScenarioUpdatedAtSort | Unset, data)

        sort = _parse_sort(d.pop("sort", UNSET))

        list_scenario_params = cls(filters=filters, sort=sort)

        list_scenario_params.additional_properties = d
        return list_scenario_params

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
