from enum import Enum


class SimulationScenarioPassThreshold(str, Enum):
    GREEN = "green"
    YELLOW = "yellow"

    def __str__(self) -> str:
        return str(self.value)
