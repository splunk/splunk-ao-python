from enum import Enum


class AnnotationQueueAction(str, Enum):
    ASSIGN_RECORDS = "assign_records"
    DELETE = "delete"
    RECORD_ANNOTATION = "record_annotation"
    SHARE = "share"
    UPDATE = "update"
    UPDATE_SETTINGS = "update_settings"

    def __str__(self) -> str:
        return str(self.value)
