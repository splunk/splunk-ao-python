from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, TypeVar, cast

from attrs import define as _attrs_define

if TYPE_CHECKING:
    from ..models.annotation_queue_records_by_filter_tree import AnnotationQueueRecordsByFilterTree
    from ..models.annotation_queue_records_by_record_i_ds import AnnotationQueueRecordsByRecordIDs


T = TypeVar("T", bound="AssignRecordsToAnnotatorsRequest")


@_attrs_define
class AssignRecordsToAnnotatorsRequest:
    """Request to assign queue records to annotators. It only adds assignments and never removes any.

    Attributes:
        record_selector (AnnotationQueueRecordsByFilterTree | AnnotationQueueRecordsByRecordIDs): Selector to specify
            which records to assign (either by record IDs or filter tree)
        user_ids (list[str]): Users to assign. Each must be an owner or an annotator of the queue.
    """

    record_selector: AnnotationQueueRecordsByFilterTree | AnnotationQueueRecordsByRecordIDs
    user_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        from ..models.annotation_queue_records_by_record_i_ds import AnnotationQueueRecordsByRecordIDs

        record_selector: dict[str, Any]
        if isinstance(self.record_selector, AnnotationQueueRecordsByRecordIDs):
            record_selector = self.record_selector.to_dict()
        else:
            record_selector = self.record_selector.to_dict()

        user_ids = self.user_ids

        field_dict: dict[str, Any] = {}

        field_dict.update({"record_selector": record_selector, "user_ids": user_ids})

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.annotation_queue_records_by_filter_tree import AnnotationQueueRecordsByFilterTree
        from ..models.annotation_queue_records_by_record_i_ds import AnnotationQueueRecordsByRecordIDs

        d = dict(src_dict)

        def _parse_record_selector(
            data: object,
        ) -> AnnotationQueueRecordsByFilterTree | AnnotationQueueRecordsByRecordIDs:
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                record_selector_type_0 = AnnotationQueueRecordsByRecordIDs.from_dict(data)

                return record_selector_type_0
            except:  # noqa: E722
                pass
            if not isinstance(data, dict):
                raise TypeError()
            record_selector_type_1 = AnnotationQueueRecordsByFilterTree.from_dict(data)

            return record_selector_type_1

        record_selector = _parse_record_selector(d.pop("record_selector"))

        user_ids = cast(list[str], d.pop("user_ids"))

        assign_records_to_annotators_request = cls(record_selector=record_selector, user_ids=user_ids)

        return assign_records_to_annotators_request
