from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.simulation_tool_call_simulate_request_arguments import SimulationToolCallSimulateRequestArguments


T = TypeVar("T", bound="SimulationToolCallSimulateRequest")


@_attrs_define
class SimulationToolCallSimulateRequest:
    """
    Attributes:
        tool_name (str):
        arguments (SimulationToolCallSimulateRequestArguments | Unset):
    """

    tool_name: str
    arguments: SimulationToolCallSimulateRequestArguments | Unset = UNSET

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
        from ..models.simulation_tool_call_simulate_request_arguments import SimulationToolCallSimulateRequestArguments

        d = dict(src_dict)
        tool_name = d.pop("tool_name")

        _arguments = d.pop("arguments", UNSET)
        arguments: SimulationToolCallSimulateRequestArguments | Unset
        if isinstance(_arguments, Unset):
            arguments = UNSET
        else:
            arguments = SimulationToolCallSimulateRequestArguments.from_dict(_arguments)

        simulation_tool_call_simulate_request = cls(tool_name=tool_name, arguments=arguments)

        return simulation_tool_call_simulate_request
