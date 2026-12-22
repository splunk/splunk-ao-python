from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.annotation_status import AnnotationStatus
from ..models.content_modality import ContentModality
from ..models.control_applies_to import ControlAppliesTo
from ..models.control_check_stage import ControlCheckStage
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.control_result import ControlResult
    from ..models.file_content_part import FileContentPart
    from ..models.message_input import MessageInput
    from ..models.metrics import Metrics
    from ..models.partial_extended_control_span_record_input_annotation_aggregates import (
        PartialExtendedControlSpanRecordInputAnnotationAggregates,
    )
    from ..models.partial_extended_control_span_record_input_annotation_agreement import (
        PartialExtendedControlSpanRecordInputAnnotationAgreement,
    )
    from ..models.partial_extended_control_span_record_input_annotations import (
        PartialExtendedControlSpanRecordInputAnnotations,
    )
    from ..models.partial_extended_control_span_record_input_dataset_metadata import (
        PartialExtendedControlSpanRecordInputDatasetMetadata,
    )
    from ..models.partial_extended_control_span_record_input_feedback_rating_info import (
        PartialExtendedControlSpanRecordInputFeedbackRatingInfo,
    )
    from ..models.partial_extended_control_span_record_input_files_type_0 import (
        PartialExtendedControlSpanRecordInputFilesType0,
    )
    from ..models.partial_extended_control_span_record_input_metric_info_type_0 import (
        PartialExtendedControlSpanRecordInputMetricInfoType0,
    )
    from ..models.partial_extended_control_span_record_input_user_metadata import (
        PartialExtendedControlSpanRecordInputUserMetadata,
    )
    from ..models.text_content_part import TextContentPart


T = TypeVar("T", bound="PartialExtendedControlSpanRecordInput")


@_attrs_define
class PartialExtendedControlSpanRecordInput:
    """
    Attributes:
        type_ (Literal['control'] | Unset): Type of the trace, span or session. Default: 'control'.
        input_ (list[FileContentPart | TextContentPart] | list[MessageInput] | str | Unset): Input to the trace or span.
            Default: ''.
        redacted_input (list[FileContentPart | TextContentPart] | list[MessageInput] | None | str | Unset): Redacted
            input of the trace or span.
        output (ControlResult | None | Unset): Output of the trace or span.
        redacted_output (ControlResult | None | Unset): Redacted output of the trace or span.
        name (str | Unset): Name of the trace, span or session. Default: ''.
        created_at (datetime.datetime | Unset): Timestamp of the trace or span's creation.
        user_metadata (PartialExtendedControlSpanRecordInputUserMetadata | Unset): Metadata associated with this trace
            or span.
        tags (list[str] | Unset): Tags associated with this trace or span.
        status_code (int | None | Unset): Status code of the trace or span. Used for logging failure or error states.
        metrics (Metrics | Unset):
        external_id (None | str | Unset): A user-provided session, trace or span ID.
        dataset_input (None | str | Unset): Input to the dataset associated with this trace
        dataset_output (None | str | Unset): Output from the dataset associated with this trace
        dataset_metadata (PartialExtendedControlSpanRecordInputDatasetMetadata | Unset): Metadata from the dataset
            associated with this trace
        id (None | Unset | UUID): Galileo ID of the session, trace or span
        session_id (None | Unset | UUID): Galileo ID of the session containing the trace (or the same value as id for a
            trace)
        trace_id (None | str | Unset): Galileo ID of the trace containing the span (or the same value as id for a trace)
        project_id (None | Unset | UUID): Galileo ID of the project associated with this trace or span
        run_id (None | Unset | UUID): Galileo ID of the run (log stream or experiment) associated with this trace or
            span
        updated_at (datetime.datetime | None | Unset): Timestamp of the session or trace or span's last update
        has_children (bool | None | Unset): Whether or not this trace or span has child spans
        metrics_batch_id (None | str | Unset): Galileo ID of the metrics batch associated with this trace or span
        session_batch_id (None | str | Unset): Galileo ID of the metrics batch associated with this trace or span
        feedback_rating_info (PartialExtendedControlSpanRecordInputFeedbackRatingInfo | Unset): Feedback information
            related to the record
        annotations (PartialExtendedControlSpanRecordInputAnnotations | Unset): Annotations keyed by template ID and
            annotator ID
        file_ids (list[str] | Unset): IDs of files associated with this record
        file_modalities (list[ContentModality] | Unset): Modalities of files associated with this record
        annotation_aggregates (PartialExtendedControlSpanRecordInputAnnotationAggregates | Unset): Annotation aggregate
            information keyed by template ID
        annotation_agreement (PartialExtendedControlSpanRecordInputAnnotationAgreement | Unset): Annotation agreement
            scores keyed by template ID
        overall_annotation_agreement (float | None | Unset): Average annotation agreement across all templates in the
            queue
        annotation_queue_ids (list[str] | Unset): IDs of annotation queues this record is in
        fully_annotated (bool | None | Unset): Whether every field is annotated by every annotator in the queue
        annotation_status (AnnotationStatus | None | Unset): Annotation review status of the record
        annotated_members (list[str] | None | Unset): Emails of tracked queue members who rated the record
        assigned_to (list[str] | None | Unset): Emails of the annotators assigned the record in the annotation queue
        progress_message (str | Unset): Runner progress text written directly to CH span Default: ''.
        error_message (str | Unset): Runner error text written directly to CH span Default: ''.
        metric_info (None | PartialExtendedControlSpanRecordInputMetricInfoType0 | Unset): Detailed information about
            the metrics associated with this trace or span
        files (None | PartialExtendedControlSpanRecordInputFilesType0 | Unset): File metadata keyed by file ID for files
            associated with this record
        parent_id (None | Unset | UUID): Galileo ID of the parent of this span
        is_complete (bool | Unset): Whether the parent trace is complete or not Default: True.
        step_number (int | None | Unset): Topological step number of the span.
        control_id (int | None | Unset): Identifier of the control definition that produced this span.
        agent_name (None | str | Unset): Normalized agent name associated with this control execution.
        check_stage (ControlCheckStage | None | Unset): Execution stage where the control ran, typically 'pre' or
            'post'.
        applies_to (ControlAppliesTo | None | Unset): Parent execution type the control applied to, for example
            'llm_call' or 'tool_call'.
        evaluator_name (None | str | Unset): Representative evaluator name for this control span. For composite
            controls, this is the primary evaluator chosen for observability identity.
        selector_path (None | str | Unset): Representative selector path for this control span. For composite controls,
            this is the primary selector path chosen for observability identity.
    """

    type_: Literal["control"] | Unset = "control"
    input_: list[FileContentPart | TextContentPart] | list[MessageInput] | str | Unset = ""
    redacted_input: list[FileContentPart | TextContentPart] | list[MessageInput] | None | str | Unset = UNSET
    output: ControlResult | None | Unset = UNSET
    redacted_output: ControlResult | None | Unset = UNSET
    name: str | Unset = ""
    created_at: datetime.datetime | Unset = UNSET
    user_metadata: PartialExtendedControlSpanRecordInputUserMetadata | Unset = UNSET
    tags: list[str] | Unset = UNSET
    status_code: int | None | Unset = UNSET
    metrics: Metrics | Unset = UNSET
    external_id: None | str | Unset = UNSET
    dataset_input: None | str | Unset = UNSET
    dataset_output: None | str | Unset = UNSET
    dataset_metadata: PartialExtendedControlSpanRecordInputDatasetMetadata | Unset = UNSET
    id: None | Unset | UUID = UNSET
    session_id: None | Unset | UUID = UNSET
    trace_id: None | str | Unset = UNSET
    project_id: None | Unset | UUID = UNSET
    run_id: None | Unset | UUID = UNSET
    updated_at: datetime.datetime | None | Unset = UNSET
    has_children: bool | None | Unset = UNSET
    metrics_batch_id: None | str | Unset = UNSET
    session_batch_id: None | str | Unset = UNSET
    feedback_rating_info: PartialExtendedControlSpanRecordInputFeedbackRatingInfo | Unset = UNSET
    annotations: PartialExtendedControlSpanRecordInputAnnotations | Unset = UNSET
    file_ids: list[str] | Unset = UNSET
    file_modalities: list[ContentModality] | Unset = UNSET
    annotation_aggregates: PartialExtendedControlSpanRecordInputAnnotationAggregates | Unset = UNSET
    annotation_agreement: PartialExtendedControlSpanRecordInputAnnotationAgreement | Unset = UNSET
    overall_annotation_agreement: float | None | Unset = UNSET
    annotation_queue_ids: list[str] | Unset = UNSET
    fully_annotated: bool | None | Unset = UNSET
    annotation_status: AnnotationStatus | None | Unset = UNSET
    annotated_members: list[str] | None | Unset = UNSET
    assigned_to: list[str] | None | Unset = UNSET
    progress_message: str | Unset = ""
    error_message: str | Unset = ""
    metric_info: None | PartialExtendedControlSpanRecordInputMetricInfoType0 | Unset = UNSET
    files: None | PartialExtendedControlSpanRecordInputFilesType0 | Unset = UNSET
    parent_id: None | Unset | UUID = UNSET
    is_complete: bool | Unset = True
    step_number: int | None | Unset = UNSET
    control_id: int | None | Unset = UNSET
    agent_name: None | str | Unset = UNSET
    check_stage: ControlCheckStage | None | Unset = UNSET
    applies_to: ControlAppliesTo | None | Unset = UNSET
    evaluator_name: None | str | Unset = UNSET
    selector_path: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.control_result import ControlResult
        from ..models.partial_extended_control_span_record_input_files_type_0 import (
            PartialExtendedControlSpanRecordInputFilesType0,
        )
        from ..models.partial_extended_control_span_record_input_metric_info_type_0 import (
            PartialExtendedControlSpanRecordInputMetricInfoType0,
        )
        from ..models.text_content_part import TextContentPart

        type_ = self.type_

        input_: list[dict[str, Any]] | str | Unset
        if isinstance(self.input_, Unset):
            input_ = UNSET
        elif isinstance(self.input_, list):
            input_ = []
            for input_type_1_item_data in self.input_:
                input_type_1_item = input_type_1_item_data.to_dict()
                input_.append(input_type_1_item)

        elif isinstance(self.input_, list):
            input_ = []
            for input_type_2_item_data in self.input_:
                input_type_2_item: dict[str, Any]
                if isinstance(input_type_2_item_data, TextContentPart):
                    input_type_2_item = input_type_2_item_data.to_dict()
                else:
                    input_type_2_item = input_type_2_item_data.to_dict()

                input_.append(input_type_2_item)

        else:
            input_ = self.input_

        redacted_input: list[dict[str, Any]] | None | str | Unset
        if isinstance(self.redacted_input, Unset):
            redacted_input = UNSET
        elif isinstance(self.redacted_input, list):
            redacted_input = []
            for redacted_input_type_1_item_data in self.redacted_input:
                redacted_input_type_1_item = redacted_input_type_1_item_data.to_dict()
                redacted_input.append(redacted_input_type_1_item)

        elif isinstance(self.redacted_input, list):
            redacted_input = []
            for redacted_input_type_2_item_data in self.redacted_input:
                redacted_input_type_2_item: dict[str, Any]
                if isinstance(redacted_input_type_2_item_data, TextContentPart):
                    redacted_input_type_2_item = redacted_input_type_2_item_data.to_dict()
                else:
                    redacted_input_type_2_item = redacted_input_type_2_item_data.to_dict()

                redacted_input.append(redacted_input_type_2_item)

        else:
            redacted_input = self.redacted_input

        output: dict[str, Any] | None | Unset
        if isinstance(self.output, Unset):
            output = UNSET
        elif isinstance(self.output, ControlResult):
            output = self.output.to_dict()
        else:
            output = self.output

        redacted_output: dict[str, Any] | None | Unset
        if isinstance(self.redacted_output, Unset):
            redacted_output = UNSET
        elif isinstance(self.redacted_output, ControlResult):
            redacted_output = self.redacted_output.to_dict()
        else:
            redacted_output = self.redacted_output

        name = self.name

        created_at: str | Unset = UNSET
        if not isinstance(self.created_at, Unset):
            created_at = self.created_at.isoformat()

        user_metadata: dict[str, Any] | Unset = UNSET
        if not isinstance(self.user_metadata, Unset):
            user_metadata = self.user_metadata.to_dict()

        tags: list[str] | Unset = UNSET
        if not isinstance(self.tags, Unset):
            tags = self.tags

        status_code: int | None | Unset
        if isinstance(self.status_code, Unset):
            status_code = UNSET
        else:
            status_code = self.status_code

        metrics: dict[str, Any] | Unset = UNSET
        if not isinstance(self.metrics, Unset):
            metrics = self.metrics.to_dict()

        external_id: None | str | Unset
        if isinstance(self.external_id, Unset):
            external_id = UNSET
        else:
            external_id = self.external_id

        dataset_input: None | str | Unset
        if isinstance(self.dataset_input, Unset):
            dataset_input = UNSET
        else:
            dataset_input = self.dataset_input

        dataset_output: None | str | Unset
        if isinstance(self.dataset_output, Unset):
            dataset_output = UNSET
        else:
            dataset_output = self.dataset_output

        dataset_metadata: dict[str, Any] | Unset = UNSET
        if not isinstance(self.dataset_metadata, Unset):
            dataset_metadata = self.dataset_metadata.to_dict()

        id: None | str | Unset
        if isinstance(self.id, Unset):
            id = UNSET
        elif isinstance(self.id, UUID):
            id = str(self.id)
        else:
            id = self.id

        session_id: None | str | Unset
        if isinstance(self.session_id, Unset):
            session_id = UNSET
        elif isinstance(self.session_id, UUID):
            session_id = str(self.session_id)
        else:
            session_id = self.session_id

        trace_id: None | str | Unset
        if isinstance(self.trace_id, Unset):
            trace_id = UNSET
        else:
            trace_id = self.trace_id

        project_id: None | str | Unset
        if isinstance(self.project_id, Unset):
            project_id = UNSET
        elif isinstance(self.project_id, UUID):
            project_id = str(self.project_id)
        else:
            project_id = self.project_id

        run_id: None | str | Unset
        if isinstance(self.run_id, Unset):
            run_id = UNSET
        elif isinstance(self.run_id, UUID):
            run_id = str(self.run_id)
        else:
            run_id = self.run_id

        updated_at: None | str | Unset
        if isinstance(self.updated_at, Unset):
            updated_at = UNSET
        elif isinstance(self.updated_at, datetime.datetime):
            updated_at = self.updated_at.isoformat()
        else:
            updated_at = self.updated_at

        has_children: bool | None | Unset
        if isinstance(self.has_children, Unset):
            has_children = UNSET
        else:
            has_children = self.has_children

        metrics_batch_id: None | str | Unset
        if isinstance(self.metrics_batch_id, Unset):
            metrics_batch_id = UNSET
        else:
            metrics_batch_id = self.metrics_batch_id

        session_batch_id: None | str | Unset
        if isinstance(self.session_batch_id, Unset):
            session_batch_id = UNSET
        else:
            session_batch_id = self.session_batch_id

        feedback_rating_info: dict[str, Any] | Unset = UNSET
        if not isinstance(self.feedback_rating_info, Unset):
            feedback_rating_info = self.feedback_rating_info.to_dict()

        annotations: dict[str, Any] | Unset = UNSET
        if not isinstance(self.annotations, Unset):
            annotations = self.annotations.to_dict()

        file_ids: list[str] | Unset = UNSET
        if not isinstance(self.file_ids, Unset):
            file_ids = self.file_ids

        file_modalities: list[str] | Unset = UNSET
        if not isinstance(self.file_modalities, Unset):
            file_modalities = []
            for file_modalities_item_data in self.file_modalities:
                file_modalities_item = file_modalities_item_data.value
                file_modalities.append(file_modalities_item)

        annotation_aggregates: dict[str, Any] | Unset = UNSET
        if not isinstance(self.annotation_aggregates, Unset):
            annotation_aggregates = self.annotation_aggregates.to_dict()

        annotation_agreement: dict[str, Any] | Unset = UNSET
        if not isinstance(self.annotation_agreement, Unset):
            annotation_agreement = self.annotation_agreement.to_dict()

        overall_annotation_agreement: float | None | Unset
        if isinstance(self.overall_annotation_agreement, Unset):
            overall_annotation_agreement = UNSET
        else:
            overall_annotation_agreement = self.overall_annotation_agreement

        annotation_queue_ids: list[str] | Unset = UNSET
        if not isinstance(self.annotation_queue_ids, Unset):
            annotation_queue_ids = self.annotation_queue_ids

        fully_annotated: bool | None | Unset
        if isinstance(self.fully_annotated, Unset):
            fully_annotated = UNSET
        else:
            fully_annotated = self.fully_annotated

        annotation_status: None | str | Unset
        if isinstance(self.annotation_status, Unset):
            annotation_status = UNSET
        elif isinstance(self.annotation_status, AnnotationStatus):
            annotation_status = self.annotation_status.value
        else:
            annotation_status = self.annotation_status

        annotated_members: list[str] | None | Unset
        if isinstance(self.annotated_members, Unset):
            annotated_members = UNSET
        elif isinstance(self.annotated_members, list):
            annotated_members = self.annotated_members

        else:
            annotated_members = self.annotated_members

        assigned_to: list[str] | None | Unset
        if isinstance(self.assigned_to, Unset):
            assigned_to = UNSET
        elif isinstance(self.assigned_to, list):
            assigned_to = self.assigned_to

        else:
            assigned_to = self.assigned_to

        progress_message = self.progress_message

        error_message = self.error_message

        metric_info: dict[str, Any] | None | Unset
        if isinstance(self.metric_info, Unset):
            metric_info = UNSET
        elif isinstance(self.metric_info, PartialExtendedControlSpanRecordInputMetricInfoType0):
            metric_info = self.metric_info.to_dict()
        else:
            metric_info = self.metric_info

        files: dict[str, Any] | None | Unset
        if isinstance(self.files, Unset):
            files = UNSET
        elif isinstance(self.files, PartialExtendedControlSpanRecordInputFilesType0):
            files = self.files.to_dict()
        else:
            files = self.files

        parent_id: None | str | Unset
        if isinstance(self.parent_id, Unset):
            parent_id = UNSET
        elif isinstance(self.parent_id, UUID):
            parent_id = str(self.parent_id)
        else:
            parent_id = self.parent_id

        is_complete = self.is_complete

        step_number: int | None | Unset
        if isinstance(self.step_number, Unset):
            step_number = UNSET
        else:
            step_number = self.step_number

        control_id: int | None | Unset
        if isinstance(self.control_id, Unset):
            control_id = UNSET
        else:
            control_id = self.control_id

        agent_name: None | str | Unset
        if isinstance(self.agent_name, Unset):
            agent_name = UNSET
        else:
            agent_name = self.agent_name

        check_stage: None | str | Unset
        if isinstance(self.check_stage, Unset):
            check_stage = UNSET
        elif isinstance(self.check_stage, ControlCheckStage):
            check_stage = self.check_stage.value
        else:
            check_stage = self.check_stage

        applies_to: None | str | Unset
        if isinstance(self.applies_to, Unset):
            applies_to = UNSET
        elif isinstance(self.applies_to, ControlAppliesTo):
            applies_to = self.applies_to.value
        else:
            applies_to = self.applies_to

        evaluator_name: None | str | Unset
        if isinstance(self.evaluator_name, Unset):
            evaluator_name = UNSET
        else:
            evaluator_name = self.evaluator_name

        selector_path: None | str | Unset
        if isinstance(self.selector_path, Unset):
            selector_path = UNSET
        else:
            selector_path = self.selector_path

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({})
        if type_ is not UNSET:
            field_dict["type"] = type_
        if input_ is not UNSET:
            field_dict["input"] = input_
        if redacted_input is not UNSET:
            field_dict["redacted_input"] = redacted_input
        if output is not UNSET:
            field_dict["output"] = output
        if redacted_output is not UNSET:
            field_dict["redacted_output"] = redacted_output
        if name is not UNSET:
            field_dict["name"] = name
        if created_at is not UNSET:
            field_dict["created_at"] = created_at
        if user_metadata is not UNSET:
            field_dict["user_metadata"] = user_metadata
        if tags is not UNSET:
            field_dict["tags"] = tags
        if status_code is not UNSET:
            field_dict["status_code"] = status_code
        if metrics is not UNSET:
            field_dict["metrics"] = metrics
        if external_id is not UNSET:
            field_dict["external_id"] = external_id
        if dataset_input is not UNSET:
            field_dict["dataset_input"] = dataset_input
        if dataset_output is not UNSET:
            field_dict["dataset_output"] = dataset_output
        if dataset_metadata is not UNSET:
            field_dict["dataset_metadata"] = dataset_metadata
        if id is not UNSET:
            field_dict["id"] = id
        if session_id is not UNSET:
            field_dict["session_id"] = session_id
        if trace_id is not UNSET:
            field_dict["trace_id"] = trace_id
        if project_id is not UNSET:
            field_dict["project_id"] = project_id
        if run_id is not UNSET:
            field_dict["run_id"] = run_id
        if updated_at is not UNSET:
            field_dict["updated_at"] = updated_at
        if has_children is not UNSET:
            field_dict["has_children"] = has_children
        if metrics_batch_id is not UNSET:
            field_dict["metrics_batch_id"] = metrics_batch_id
        if session_batch_id is not UNSET:
            field_dict["session_batch_id"] = session_batch_id
        if feedback_rating_info is not UNSET:
            field_dict["feedback_rating_info"] = feedback_rating_info
        if annotations is not UNSET:
            field_dict["annotations"] = annotations
        if file_ids is not UNSET:
            field_dict["file_ids"] = file_ids
        if file_modalities is not UNSET:
            field_dict["file_modalities"] = file_modalities
        if annotation_aggregates is not UNSET:
            field_dict["annotation_aggregates"] = annotation_aggregates
        if annotation_agreement is not UNSET:
            field_dict["annotation_agreement"] = annotation_agreement
        if overall_annotation_agreement is not UNSET:
            field_dict["overall_annotation_agreement"] = overall_annotation_agreement
        if annotation_queue_ids is not UNSET:
            field_dict["annotation_queue_ids"] = annotation_queue_ids
        if fully_annotated is not UNSET:
            field_dict["fully_annotated"] = fully_annotated
        if annotation_status is not UNSET:
            field_dict["annotation_status"] = annotation_status
        if annotated_members is not UNSET:
            field_dict["annotated_members"] = annotated_members
        if assigned_to is not UNSET:
            field_dict["assigned_to"] = assigned_to
        if progress_message is not UNSET:
            field_dict["progress_message"] = progress_message
        if error_message is not UNSET:
            field_dict["error_message"] = error_message
        if metric_info is not UNSET:
            field_dict["metric_info"] = metric_info
        if files is not UNSET:
            field_dict["files"] = files
        if parent_id is not UNSET:
            field_dict["parent_id"] = parent_id
        if is_complete is not UNSET:
            field_dict["is_complete"] = is_complete
        if step_number is not UNSET:
            field_dict["step_number"] = step_number
        if control_id is not UNSET:
            field_dict["control_id"] = control_id
        if agent_name is not UNSET:
            field_dict["agent_name"] = agent_name
        if check_stage is not UNSET:
            field_dict["check_stage"] = check_stage
        if applies_to is not UNSET:
            field_dict["applies_to"] = applies_to
        if evaluator_name is not UNSET:
            field_dict["evaluator_name"] = evaluator_name
        if selector_path is not UNSET:
            field_dict["selector_path"] = selector_path

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.control_result import ControlResult
        from ..models.file_content_part import FileContentPart
        from ..models.message_input import MessageInput
        from ..models.metrics import Metrics
        from ..models.partial_extended_control_span_record_input_annotation_aggregates import (
            PartialExtendedControlSpanRecordInputAnnotationAggregates,
        )
        from ..models.partial_extended_control_span_record_input_annotation_agreement import (
            PartialExtendedControlSpanRecordInputAnnotationAgreement,
        )
        from ..models.partial_extended_control_span_record_input_annotations import (
            PartialExtendedControlSpanRecordInputAnnotations,
        )
        from ..models.partial_extended_control_span_record_input_dataset_metadata import (
            PartialExtendedControlSpanRecordInputDatasetMetadata,
        )
        from ..models.partial_extended_control_span_record_input_feedback_rating_info import (
            PartialExtendedControlSpanRecordInputFeedbackRatingInfo,
        )
        from ..models.partial_extended_control_span_record_input_files_type_0 import (
            PartialExtendedControlSpanRecordInputFilesType0,
        )
        from ..models.partial_extended_control_span_record_input_metric_info_type_0 import (
            PartialExtendedControlSpanRecordInputMetricInfoType0,
        )
        from ..models.partial_extended_control_span_record_input_user_metadata import (
            PartialExtendedControlSpanRecordInputUserMetadata,
        )
        from ..models.text_content_part import TextContentPart

        d = dict(src_dict)
        type_ = cast(Literal["control"] | Unset, d.pop("type", UNSET))
        if type_ != "control" and not isinstance(type_, Unset):
            raise ValueError(f"type must match const 'control', got '{type_}'")

        def _parse_input_(data: object) -> list[FileContentPart | TextContentPart] | list[MessageInput] | str | Unset:
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                input_type_1 = []
                _input_type_1 = data
                for input_type_1_item_data in _input_type_1:
                    input_type_1_item = MessageInput.from_dict(input_type_1_item_data)

                    input_type_1.append(input_type_1_item)

                return input_type_1
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, list):
                    raise TypeError()
                input_type_2 = []
                _input_type_2 = data
                for input_type_2_item_data in _input_type_2:

                    def _parse_input_type_2_item(data: object) -> FileContentPart | TextContentPart:
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            input_type_2_item_type_0 = TextContentPart.from_dict(data)

                            return input_type_2_item_type_0
                        except:  # noqa: E722
                            pass
                        if not isinstance(data, dict):
                            raise TypeError()
                        input_type_2_item_type_1 = FileContentPart.from_dict(data)

                        return input_type_2_item_type_1

                    input_type_2_item = _parse_input_type_2_item(input_type_2_item_data)

                    input_type_2.append(input_type_2_item)

                return input_type_2
            except:  # noqa: E722
                pass
            return cast(list[FileContentPart | TextContentPart] | list[MessageInput] | str | Unset, data)

        input_ = _parse_input_(d.pop("input", UNSET))

        def _parse_redacted_input(
            data: object,
        ) -> list[FileContentPart | TextContentPart] | list[MessageInput] | None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                redacted_input_type_1 = []
                _redacted_input_type_1 = data
                for redacted_input_type_1_item_data in _redacted_input_type_1:
                    redacted_input_type_1_item = MessageInput.from_dict(redacted_input_type_1_item_data)

                    redacted_input_type_1.append(redacted_input_type_1_item)

                return redacted_input_type_1
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, list):
                    raise TypeError()
                redacted_input_type_2 = []
                _redacted_input_type_2 = data
                for redacted_input_type_2_item_data in _redacted_input_type_2:

                    def _parse_redacted_input_type_2_item(data: object) -> FileContentPart | TextContentPart:
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            redacted_input_type_2_item_type_0 = TextContentPart.from_dict(data)

                            return redacted_input_type_2_item_type_0
                        except:  # noqa: E722
                            pass
                        if not isinstance(data, dict):
                            raise TypeError()
                        redacted_input_type_2_item_type_1 = FileContentPart.from_dict(data)

                        return redacted_input_type_2_item_type_1

                    redacted_input_type_2_item = _parse_redacted_input_type_2_item(redacted_input_type_2_item_data)

                    redacted_input_type_2.append(redacted_input_type_2_item)

                return redacted_input_type_2
            except:  # noqa: E722
                pass
            return cast(list[FileContentPart | TextContentPart] | list[MessageInput] | None | str | Unset, data)

        redacted_input = _parse_redacted_input(d.pop("redacted_input", UNSET))

        def _parse_output(data: object) -> ControlResult | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                output_type_0 = ControlResult.from_dict(data)

                return output_type_0
            except:  # noqa: E722
                pass
            return cast(ControlResult | None | Unset, data)

        output = _parse_output(d.pop("output", UNSET))

        def _parse_redacted_output(data: object) -> ControlResult | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                redacted_output_type_0 = ControlResult.from_dict(data)

                return redacted_output_type_0
            except:  # noqa: E722
                pass
            return cast(ControlResult | None | Unset, data)

        redacted_output = _parse_redacted_output(d.pop("redacted_output", UNSET))

        name = d.pop("name", UNSET)

        _created_at = d.pop("created_at", UNSET)
        created_at: datetime.datetime | Unset
        if isinstance(_created_at, Unset):
            created_at = UNSET
        else:
            created_at = datetime.datetime.fromisoformat(_created_at)

        _user_metadata = d.pop("user_metadata", UNSET)
        user_metadata: PartialExtendedControlSpanRecordInputUserMetadata | Unset
        if isinstance(_user_metadata, Unset):
            user_metadata = UNSET
        else:
            user_metadata = PartialExtendedControlSpanRecordInputUserMetadata.from_dict(_user_metadata)

        tags = cast(list[str], d.pop("tags", UNSET))

        def _parse_status_code(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        status_code = _parse_status_code(d.pop("status_code", UNSET))

        _metrics = d.pop("metrics", UNSET)
        metrics: Metrics | Unset
        if isinstance(_metrics, Unset):
            metrics = UNSET
        else:
            metrics = Metrics.from_dict(_metrics)

        def _parse_external_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        external_id = _parse_external_id(d.pop("external_id", UNSET))

        def _parse_dataset_input(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        dataset_input = _parse_dataset_input(d.pop("dataset_input", UNSET))

        def _parse_dataset_output(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        dataset_output = _parse_dataset_output(d.pop("dataset_output", UNSET))

        _dataset_metadata = d.pop("dataset_metadata", UNSET)
        dataset_metadata: PartialExtendedControlSpanRecordInputDatasetMetadata | Unset
        if isinstance(_dataset_metadata, Unset):
            dataset_metadata = UNSET
        else:
            dataset_metadata = PartialExtendedControlSpanRecordInputDatasetMetadata.from_dict(_dataset_metadata)

        def _parse_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                id_type_0 = UUID(data)

                return id_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UUID, data)

        id = _parse_id(d.pop("id", UNSET))

        def _parse_session_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                session_id_type_0 = UUID(data)

                return session_id_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UUID, data)

        session_id = _parse_session_id(d.pop("session_id", UNSET))

        def _parse_trace_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        trace_id = _parse_trace_id(d.pop("trace_id", UNSET))

        def _parse_project_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                project_id_type_0 = UUID(data)

                return project_id_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UUID, data)

        project_id = _parse_project_id(d.pop("project_id", UNSET))

        def _parse_run_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                run_id_type_0 = UUID(data)

                return run_id_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UUID, data)

        run_id = _parse_run_id(d.pop("run_id", UNSET))

        def _parse_updated_at(data: object) -> datetime.datetime | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                updated_at_type_0 = datetime.datetime.fromisoformat(data)

                return updated_at_type_0
            except:  # noqa: E722
                pass
            return cast(datetime.datetime | None | Unset, data)

        updated_at = _parse_updated_at(d.pop("updated_at", UNSET))

        def _parse_has_children(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        has_children = _parse_has_children(d.pop("has_children", UNSET))

        def _parse_metrics_batch_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        metrics_batch_id = _parse_metrics_batch_id(d.pop("metrics_batch_id", UNSET))

        def _parse_session_batch_id(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        session_batch_id = _parse_session_batch_id(d.pop("session_batch_id", UNSET))

        _feedback_rating_info = d.pop("feedback_rating_info", UNSET)
        feedback_rating_info: PartialExtendedControlSpanRecordInputFeedbackRatingInfo | Unset
        if isinstance(_feedback_rating_info, Unset):
            feedback_rating_info = UNSET
        else:
            feedback_rating_info = PartialExtendedControlSpanRecordInputFeedbackRatingInfo.from_dict(
                _feedback_rating_info
            )

        _annotations = d.pop("annotations", UNSET)
        annotations: PartialExtendedControlSpanRecordInputAnnotations | Unset
        if isinstance(_annotations, Unset):
            annotations = UNSET
        else:
            annotations = PartialExtendedControlSpanRecordInputAnnotations.from_dict(_annotations)

        file_ids = cast(list[str], d.pop("file_ids", UNSET))

        _file_modalities = d.pop("file_modalities", UNSET)
        file_modalities: list[ContentModality] | Unset = UNSET
        if _file_modalities is not UNSET:
            file_modalities = []
            for file_modalities_item_data in _file_modalities:
                file_modalities_item = ContentModality(file_modalities_item_data)

                file_modalities.append(file_modalities_item)

        _annotation_aggregates = d.pop("annotation_aggregates", UNSET)
        annotation_aggregates: PartialExtendedControlSpanRecordInputAnnotationAggregates | Unset
        if isinstance(_annotation_aggregates, Unset):
            annotation_aggregates = UNSET
        else:
            annotation_aggregates = PartialExtendedControlSpanRecordInputAnnotationAggregates.from_dict(
                _annotation_aggregates
            )

        _annotation_agreement = d.pop("annotation_agreement", UNSET)
        annotation_agreement: PartialExtendedControlSpanRecordInputAnnotationAgreement | Unset
        if isinstance(_annotation_agreement, Unset):
            annotation_agreement = UNSET
        else:
            annotation_agreement = PartialExtendedControlSpanRecordInputAnnotationAgreement.from_dict(
                _annotation_agreement
            )

        def _parse_overall_annotation_agreement(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        overall_annotation_agreement = _parse_overall_annotation_agreement(d.pop("overall_annotation_agreement", UNSET))

        annotation_queue_ids = cast(list[str], d.pop("annotation_queue_ids", UNSET))

        def _parse_fully_annotated(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        fully_annotated = _parse_fully_annotated(d.pop("fully_annotated", UNSET))

        def _parse_annotation_status(data: object) -> AnnotationStatus | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                annotation_status_type_0 = AnnotationStatus(data)

                return annotation_status_type_0
            except:  # noqa: E722
                pass
            return cast(AnnotationStatus | None | Unset, data)

        annotation_status = _parse_annotation_status(d.pop("annotation_status", UNSET))

        def _parse_annotated_members(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                annotated_members_type_0 = cast(list[str], data)

                return annotated_members_type_0
            except:  # noqa: E722
                pass
            return cast(list[str] | None | Unset, data)

        annotated_members = _parse_annotated_members(d.pop("annotated_members", UNSET))

        def _parse_assigned_to(data: object) -> list[str] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                assigned_to_type_0 = cast(list[str], data)

                return assigned_to_type_0
            except:  # noqa: E722
                pass
            return cast(list[str] | None | Unset, data)

        assigned_to = _parse_assigned_to(d.pop("assigned_to", UNSET))

        progress_message = d.pop("progress_message", UNSET)

        error_message = d.pop("error_message", UNSET)

        def _parse_metric_info(data: object) -> None | PartialExtendedControlSpanRecordInputMetricInfoType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                metric_info_type_0 = PartialExtendedControlSpanRecordInputMetricInfoType0.from_dict(data)

                return metric_info_type_0
            except:  # noqa: E722
                pass
            return cast(None | PartialExtendedControlSpanRecordInputMetricInfoType0 | Unset, data)

        metric_info = _parse_metric_info(d.pop("metric_info", UNSET))

        def _parse_files(data: object) -> None | PartialExtendedControlSpanRecordInputFilesType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                files_type_0 = PartialExtendedControlSpanRecordInputFilesType0.from_dict(data)

                return files_type_0
            except:  # noqa: E722
                pass
            return cast(None | PartialExtendedControlSpanRecordInputFilesType0 | Unset, data)

        files = _parse_files(d.pop("files", UNSET))

        def _parse_parent_id(data: object) -> None | Unset | UUID:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                parent_id_type_0 = UUID(data)

                return parent_id_type_0
            except:  # noqa: E722
                pass
            return cast(None | Unset | UUID, data)

        parent_id = _parse_parent_id(d.pop("parent_id", UNSET))

        is_complete = d.pop("is_complete", UNSET)

        def _parse_step_number(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        step_number = _parse_step_number(d.pop("step_number", UNSET))

        def _parse_control_id(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        control_id = _parse_control_id(d.pop("control_id", UNSET))

        def _parse_agent_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        agent_name = _parse_agent_name(d.pop("agent_name", UNSET))

        def _parse_check_stage(data: object) -> ControlCheckStage | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                check_stage_type_0 = ControlCheckStage(data)

                return check_stage_type_0
            except:  # noqa: E722
                pass
            return cast(ControlCheckStage | None | Unset, data)

        check_stage = _parse_check_stage(d.pop("check_stage", UNSET))

        def _parse_applies_to(data: object) -> ControlAppliesTo | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                applies_to_type_0 = ControlAppliesTo(data)

                return applies_to_type_0
            except:  # noqa: E722
                pass
            return cast(ControlAppliesTo | None | Unset, data)

        applies_to = _parse_applies_to(d.pop("applies_to", UNSET))

        def _parse_evaluator_name(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        evaluator_name = _parse_evaluator_name(d.pop("evaluator_name", UNSET))

        def _parse_selector_path(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        selector_path = _parse_selector_path(d.pop("selector_path", UNSET))

        partial_extended_control_span_record_input = cls(
            type_=type_,
            input_=input_,
            redacted_input=redacted_input,
            output=output,
            redacted_output=redacted_output,
            name=name,
            created_at=created_at,
            user_metadata=user_metadata,
            tags=tags,
            status_code=status_code,
            metrics=metrics,
            external_id=external_id,
            dataset_input=dataset_input,
            dataset_output=dataset_output,
            dataset_metadata=dataset_metadata,
            id=id,
            session_id=session_id,
            trace_id=trace_id,
            project_id=project_id,
            run_id=run_id,
            updated_at=updated_at,
            has_children=has_children,
            metrics_batch_id=metrics_batch_id,
            session_batch_id=session_batch_id,
            feedback_rating_info=feedback_rating_info,
            annotations=annotations,
            file_ids=file_ids,
            file_modalities=file_modalities,
            annotation_aggregates=annotation_aggregates,
            annotation_agreement=annotation_agreement,
            overall_annotation_agreement=overall_annotation_agreement,
            annotation_queue_ids=annotation_queue_ids,
            fully_annotated=fully_annotated,
            annotation_status=annotation_status,
            annotated_members=annotated_members,
            assigned_to=assigned_to,
            progress_message=progress_message,
            error_message=error_message,
            metric_info=metric_info,
            files=files,
            parent_id=parent_id,
            is_complete=is_complete,
            step_number=step_number,
            control_id=control_id,
            agent_name=agent_name,
            check_stage=check_stage,
            applies_to=applies_to,
            evaluator_name=evaluator_name,
            selector_path=selector_path,
        )

        partial_extended_control_span_record_input.additional_properties = d
        return partial_extended_control_span_record_input

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
