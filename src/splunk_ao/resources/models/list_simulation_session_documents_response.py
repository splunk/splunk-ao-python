from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.simulation_session_document_response import SimulationSessionDocumentResponse


T = TypeVar("T", bound="ListSimulationSessionDocumentsResponse")


@_attrs_define
class ListSimulationSessionDocumentsResponse:
    """One page of a collection's documents, in key order: at most `limit` documents and at most 1 MiB.

    Attributes:
        documents (list[SimulationSessionDocumentResponse] | Unset):
        next_starting_after (None | str | Unset): The `starting_after` value of the next page. Null on the last page.
    """

    documents: list[SimulationSessionDocumentResponse] | Unset = UNSET
    next_starting_after: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        documents: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.documents, Unset):
            documents = []
            for documents_item_data in self.documents:
                documents_item = documents_item_data.to_dict()
                documents.append(documents_item)

        next_starting_after: None | str | Unset
        if isinstance(self.next_starting_after, Unset):
            next_starting_after = UNSET
        else:
            next_starting_after = self.next_starting_after

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if documents is not UNSET:
            field_dict["documents"] = documents
        if next_starting_after is not UNSET:
            field_dict["next_starting_after"] = next_starting_after

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.simulation_session_document_response import SimulationSessionDocumentResponse

        d = dict(src_dict)
        _documents = d.pop("documents", UNSET)
        documents: list[SimulationSessionDocumentResponse] | Unset = UNSET
        if _documents is not UNSET:
            documents = []
            for documents_item_data in _documents:
                documents_item = SimulationSessionDocumentResponse.from_dict(documents_item_data)

                documents.append(documents_item)

        def _parse_next_starting_after(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        next_starting_after = _parse_next_starting_after(d.pop("next_starting_after", UNSET))

        list_simulation_session_documents_response = cls(documents=documents, next_starting_after=next_starting_after)

        list_simulation_session_documents_response.additional_properties = d
        return list_simulation_session_documents_response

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
