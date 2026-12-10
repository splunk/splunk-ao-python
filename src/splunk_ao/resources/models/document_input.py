from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.document_input_metadata import DocumentInputMetadata


T = TypeVar("T", bound="DocumentInput")


@_attrs_define
class DocumentInput:
    """
    Attributes:
        page_content (str): Content of the document.
        metadata (DocumentInputMetadata | Unset):
    """

    page_content: str
    metadata: DocumentInputMetadata | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        page_content = self.page_content

        metadata: dict[str, Any] | Unset = UNSET
        if not isinstance(self.metadata, Unset):
            metadata = self.metadata.to_dict()

        field_dict: dict[str, Any] = {}

        field_dict.update({"page_content": page_content})
        if metadata is not UNSET:
            field_dict["metadata"] = metadata

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.document_input_metadata import DocumentInputMetadata

        d = dict(src_dict)
        page_content = d.pop("page_content")

        _metadata = d.pop("metadata", UNSET)
        metadata: DocumentInputMetadata | Unset
        if isinstance(_metadata, Unset):
            metadata = UNSET
        else:
            metadata = DocumentInputMetadata.from_dict(_metadata)

        document_input = cls(page_content=page_content, metadata=metadata)

        return document_input
