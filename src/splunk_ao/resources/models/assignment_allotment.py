from enum import Enum


class AssignmentAllotment(str, Enum):
    EVERYONE = "everyone"
    MANUAL = "manual"
    ROUND_ROBIN = "round_robin"

    def __str__(self) -> str:
        return str(self.value)
