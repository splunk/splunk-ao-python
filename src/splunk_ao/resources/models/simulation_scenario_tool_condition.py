from enum import Enum


class SimulationScenarioToolCondition(str, Enum):
    ERROR = "error"
    MALFORMED = "malformed"
    NONE = "none"
    SLOW = "slow"
    TIMEOUT = "timeout"

    def __str__(self) -> str:
        return str(self.value)
