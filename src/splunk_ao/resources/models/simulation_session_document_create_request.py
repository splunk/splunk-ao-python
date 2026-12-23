from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.simulation_session_document_create_request_value import SimulationSessionDocumentCreateRequestValue


T = TypeVar("T", bound="SimulationSessionDocumentCreateRequest")


@_attrs_define
class SimulationSessionDocumentCreateRequest:
    """
    Attributes:
        value (SimulationSessionDocumentCreateRequestValue):
        key (None | str | Unset): Without a key, the server generates a UUID key.
    """

    value: SimulationSessionDocumentCreateRequestValue
    key: None | str | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        value = self.value.to_dict()

        key: None | str | Unset
        if isinstance(self.key, Unset):
            key = UNSET
        else:
            key = self.key

        field_dict: dict[str, Any] = {}

        field_dict.update({"value": value})
        if key is not UNSET:
            field_dict["key"] = key

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.simulation_session_document_create_request_value import (
            SimulationSessionDocumentCreateRequestValue,
        )

        d = dict(src_dict)
        value = SimulationSessionDocumentCreateRequestValue.from_dict(d.pop("value"))

        def _parse_key(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        key = _parse_key(d.pop("key", UNSET))

        simulation_session_document_create_request = cls(value=value, key=key)

        return simulation_session_document_create_request
