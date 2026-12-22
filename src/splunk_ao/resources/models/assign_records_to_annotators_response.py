from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

T = TypeVar("T", bound="AssignRecordsToAnnotatorsResponse")


@_attrs_define
class AssignRecordsToAnnotatorsResponse:
    """Response after assigning queue records to annotators.

    Attributes:
        assignment_status (bool): True when the assignments were saved. A failure returns an error response and writes
            nothing.
    """

    assignment_status: bool
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        assignment_status = self.assignment_status

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({"assignment_status": assignment_status})

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        assignment_status = d.pop("assignment_status")

        assign_records_to_annotators_response = cls(assignment_status=assignment_status)

        assign_records_to_annotators_response.additional_properties = d
        return assign_records_to_annotators_response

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
