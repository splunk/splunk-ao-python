from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeVar

from attrs import define as _attrs_define

T = TypeVar("T", bound="CrosslinkLookupResponse")


@_attrs_define
class CrosslinkLookupResponse:
    """The resolved AO deep link.

    Attributes:
        deep_link (str): Absolute AO URL the caller renders as an href with no further construction.
    """

    deep_link: str

    def to_dict(self) -> dict[str, Any]:
        deep_link = self.deep_link

        field_dict: dict[str, Any] = {}

        field_dict.update({"deep_link": deep_link})

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        deep_link = d.pop("deep_link")

        crosslink_lookup_response = cls(deep_link=deep_link)

        return crosslink_lookup_response
