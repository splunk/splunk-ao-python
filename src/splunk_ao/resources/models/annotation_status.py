from enum import Enum


class AnnotationStatus(str, Enum):
    DONE = "DONE"
    IN_PROGRESS = "IN_PROGRESS"
    NOT_STARTED = "NOT_STARTED"
    UN_ASSIGNED = "UN_ASSIGNED"

    def __str__(self) -> str:
        return str(self.value)
