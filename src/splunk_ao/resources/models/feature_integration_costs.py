from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.integration_costs_data_point import IntegrationCostsDataPoint
    from ..models.project_integration_costs import ProjectIntegrationCosts


T = TypeVar("T", bound="FeatureIntegrationCosts")


@_attrs_define
class FeatureIntegrationCosts:
    """
    Attributes:
        feature_name (str):
        total_cost (float | Unset):  Default: 0.0.
        projects (list[ProjectIntegrationCosts] | Unset):
        data_points (list[IntegrationCostsDataPoint] | Unset):
    """

    feature_name: str
    total_cost: float | Unset = 0.0
    projects: list[ProjectIntegrationCosts] | Unset = UNSET
    data_points: list[IntegrationCostsDataPoint] | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        feature_name = self.feature_name

        total_cost = self.total_cost

        projects: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.projects, Unset):
            projects = []
            for projects_item_data in self.projects:
                projects_item = projects_item_data.to_dict()
                projects.append(projects_item)

        data_points: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.data_points, Unset):
            data_points = []
            for data_points_item_data in self.data_points:
                data_points_item = data_points_item_data.to_dict()
                data_points.append(data_points_item)

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({"feature_name": feature_name})
        if total_cost is not UNSET:
            field_dict["total_cost"] = total_cost
        if projects is not UNSET:
            field_dict["projects"] = projects
        if data_points is not UNSET:
            field_dict["data_points"] = data_points

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.integration_costs_data_point import IntegrationCostsDataPoint
        from ..models.project_integration_costs import ProjectIntegrationCosts

        d = dict(src_dict)
        feature_name = d.pop("feature_name")

        total_cost = d.pop("total_cost", UNSET)

        _projects = d.pop("projects", UNSET)
        projects: list[ProjectIntegrationCosts] | Unset = UNSET
        if _projects is not UNSET:
            projects = []
            for projects_item_data in _projects:
                projects_item = ProjectIntegrationCosts.from_dict(projects_item_data)

                projects.append(projects_item)

        _data_points = d.pop("data_points", UNSET)
        data_points: list[IntegrationCostsDataPoint] | Unset = UNSET
        if _data_points is not UNSET:
            data_points = []
            for data_points_item_data in _data_points:
                data_points_item = IntegrationCostsDataPoint.from_dict(data_points_item_data)

                data_points.append(data_points_item)

        feature_integration_costs = cls(
            feature_name=feature_name, total_cost=total_cost, projects=projects, data_points=data_points
        )

        feature_integration_costs.additional_properties = d
        return feature_integration_costs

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
