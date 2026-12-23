from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define
from attrs import field as _attrs_field

if TYPE_CHECKING:
    from ..models.simulation_session_document_response_value import SimulationSessionDocumentResponseValue


T = TypeVar("T", bound="SimulationSessionDocumentResponse")


@_attrs_define
class SimulationSessionDocumentResponse:
    """One document of a session's state. The `ETag` header of the response carries the version too.

    Attributes:
        collection (str):
        key (str):
        value (SimulationSessionDocumentResponseValue):
        version (int): Each write gives the document a higher version than any document of the session had before, so a
            document that is deleted and created again never takes an old version.
        created_at (datetime.datetime):
        updated_at (datetime.datetime):
    """

    collection: str
    key: str
    value: SimulationSessionDocumentResponseValue
    version: int
    created_at: datetime.datetime
    updated_at: datetime.datetime
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        collection = self.collection

        key = self.key

        value = self.value.to_dict()

        version = self.version

        created_at = self.created_at.isoformat()

        updated_at = self.updated_at.isoformat()

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update(
            {
                "collection": collection,
                "key": key,
                "value": value,
                "version": version,
                "created_at": created_at,
                "updated_at": updated_at,
            }
        )

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.simulation_session_document_response_value import SimulationSessionDocumentResponseValue

        d = dict(src_dict)
        collection = d.pop("collection")

        key = d.pop("key")

        value = SimulationSessionDocumentResponseValue.from_dict(d.pop("value"))

        version = d.pop("version")

        created_at = datetime.datetime.fromisoformat(d.pop("created_at"))

        updated_at = datetime.datetime.fromisoformat(d.pop("updated_at"))

        simulation_session_document_response = cls(
            collection=collection, key=key, value=value, version=version, created_at=created_at, updated_at=updated_at
        )

        simulation_session_document_response.additional_properties = d
        return simulation_session_document_response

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
