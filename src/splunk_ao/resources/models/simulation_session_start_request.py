from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.simulation_session_start_request_initial_state_type_0 import (
        SimulationSessionStartRequestInitialStateType0,
    )


T = TypeVar("T", bound="SimulationSessionStartRequest")


@_attrs_define
class SimulationSessionStartRequest:
    """
    Attributes:
        initial_state (None | SimulationSessionStartRequestInitialStateType0 | Unset): The session's first state: each
            collection name maps to its documents by key. The documents count toward the session's quotas, and a start over
            a quota gets 422. When the JSON repeats a name, the last one wins: a repeated collection name keeps only the
            documents of its last occurrence, and a repeated key in a collection keeps only its last value.
    """

    initial_state: None | SimulationSessionStartRequestInitialStateType0 | Unset = UNSET

    def to_dict(self) -> dict[str, Any]:
        from ..models.simulation_session_start_request_initial_state_type_0 import (
            SimulationSessionStartRequestInitialStateType0,
        )

        initial_state: dict[str, Any] | None | Unset
        if isinstance(self.initial_state, Unset):
            initial_state = UNSET
        elif isinstance(self.initial_state, SimulationSessionStartRequestInitialStateType0):
            initial_state = self.initial_state.to_dict()
        else:
            initial_state = self.initial_state

        field_dict: dict[str, Any] = {}

        field_dict.update({})
        if initial_state is not UNSET:
            field_dict["initial_state"] = initial_state

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.simulation_session_start_request_initial_state_type_0 import (
            SimulationSessionStartRequestInitialStateType0,
        )

        d = dict(src_dict)

        def _parse_initial_state(data: object) -> None | SimulationSessionStartRequestInitialStateType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                initial_state_type_0 = SimulationSessionStartRequestInitialStateType0.from_dict(data)

                return initial_state_type_0
            except:  # noqa: E722
                pass
            return cast(None | SimulationSessionStartRequestInitialStateType0 | Unset, data)

        initial_state = _parse_initial_state(d.pop("initial_state", UNSET))

        simulation_session_start_request = cls(initial_state=initial_state)

        return simulation_session_start_request
