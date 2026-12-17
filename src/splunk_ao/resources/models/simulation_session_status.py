from enum import Enum


class SimulationSessionStatus(str, Enum):
    ACTIVE = "active"
    ENDED = "ended"

    def __str__(self) -> str:
        return str(self.value)
