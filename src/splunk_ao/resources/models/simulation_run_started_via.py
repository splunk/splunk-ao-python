from enum import Enum


class SimulationRunStartedVia(str, Enum):
    CI = "ci"
    LOCAL = "local"

    def __str__(self) -> str:
        return str(self.value)
