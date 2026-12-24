from enum import Enum


class SimulationScenarioOrigin(str, Enum):
    AGENT_INTENT = "agent_intent"
    MANUAL = "manual"
    YAML = "yaml"

    def __str__(self) -> str:
        return str(self.value)
