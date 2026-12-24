from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.simulation_tool_call_request_arguments import SimulationToolCallRequestArguments


T = TypeVar("T", bound="SimulationToolCallRequest")


@_attrs_define
class SimulationToolCallRequest:
    """
    Attributes:
        tool_name (str):
        arguments (SimulationToolCallRequestArguments | Unset):
    """

    tool_name: str
    arguments: SimulationToolCallRequestArguments | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        tool_name = self.tool_name

        arguments: dict[str, Any] | Unset = UNSET
        if not isinstance(self.arguments, Unset):
            arguments = self.arguments.to_dict()

        field_dict: dict[str, Any] = {}

        field_dict.update({"tool_name": tool_name})
        if arguments is not UNSET:
            field_dict["arguments"] = arguments

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.simulation_tool_call_request_arguments import SimulationToolCallRequestArguments

        d = dict(src_dict)
        tool_name = d.pop("tool_name")

        _arguments = d.pop("arguments", UNSET)
        arguments: SimulationToolCallRequestArguments | Unset
        if isinstance(_arguments, Unset):
            arguments = UNSET
        else:
            arguments = SimulationToolCallRequestArguments.from_dict(_arguments)

        simulation_tool_call_request = cls(tool_name=tool_name, arguments=arguments)

        return simulation_tool_call_request
