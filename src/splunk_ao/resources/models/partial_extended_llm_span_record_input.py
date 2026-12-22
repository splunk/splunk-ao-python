from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..models.annotation_status import AnnotationStatus
from ..models.content_modality import ContentModality
from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.image_generation_event import ImageGenerationEvent
    from ..models.internal_tool_call import InternalToolCall
    from ..models.llm_metrics import LlmMetrics
    from ..models.mcp_approval_request_event import MCPApprovalRequestEvent
    from ..models.mcp_call_event import MCPCallEvent
    from ..models.mcp_list_tools_event import MCPListToolsEvent
    from ..models.message_event import MessageEvent
    from ..models.message_input import MessageInput
    from ..models.partial_extended_llm_span_record_input_annotation_aggregates import (
        PartialExtendedLlmSpanRecordInputAnnotationAggregates,
    )
    from ..models.partial_extended_llm_span_record_input_annotation_agreement import (
        PartialExtendedLlmSpanRecordInputAnnotationAgreement,
    )
    from ..models.partial_extended_llm_span_record_input_annotations import PartialExtendedLlmSpanRecordInputAnnotations
    from ..models.partial_extended_llm_span_record_input_dataset_metadata import (
        PartialExtendedLlmSpanRecordInputDatasetMetadata,
    )
    from ..models.partial_extended_llm_span_record_input_feedback_rating_info import (
        PartialExtendedLlmSpanRecordInputFeedbackRatingInfo,
    )
    from ..models.partial_extended_llm_span_record_input_files_type_0 import PartialExtendedLlmSpanRecordInputFilesType0
    from ..models.partial_extended_llm_span_record_input_metric_info_type_0 import (
        PartialExtendedLlmSpanRecordInputMetricInfoType0,
    )
    from ..models.partial_extended_llm_span_record_input_tools_type_0_item import (
        PartialExtendedLlmSpanRecordInputToolsType0Item,
    )
    from ..models.partial_extended_llm_span_record_input_user_metadata import (
        PartialExtendedLlmSpanRecordInputUserMetadata,
    )
    from ..models.reasoning_event import ReasoningEvent
    from ..models.web_search_call_event import WebSearchCallEvent


T = TypeVar("T", bound="PartialExtendedLlmSpanRecordInput")


@_attrs_define
class PartialExtendedLlmSpanRecordInput:
    """
    Attributes:
        type_ (Literal['llm'] | Unset): Type of the trace, span or session. Default: 'llm'.
        input_ (list[MessageInput] | Unset): Input to the trace or span.
        redacted_input (list[MessageInput] | None | Unset): Redacted input of the trace or span.
        output (MessageInput | Unset):
        redacted_output (MessageInput | None | Unset): Redacted output of the trace or span.
        name (str | Unset): Name of the trace, span or session. Default: ''.
        created_at (datetime.datetime | Unset): Timestamp of the trace or span's creation.
        user_metadata (PartialExtendedLlmSpanRecordInputUserMetadata | Unset): Metadata associated with this trace or
            span.
        tags (list[str] | Unset): Tags associated with this trace or span.
        status_code (int | None | Unset): Status code of the trace or span. Used for logging failure or error states.
        metrics (LlmMetrics | Unset):
        external_id (None | str | Unset): A user-provided session, trace or span ID.
        dataset_input (None | str | Unset): Input to the dataset associated with this trace
        dataset_output (None | str | Unset): Output from the dataset associated with this trace
        dataset_metadata (PartialExtendedLlmSpanRecordInputDatasetMetadata | Unset): Metadata from the dataset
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
        feedback_rating_info (PartialExtendedLlmSpanRecordInputFeedbackRatingInfo | Unset): Feedback information related
            to the record
        annotations (PartialExtendedLlmSpanRecordInputAnnotations | Unset): Annotations keyed by template ID and
            annotator ID
        file_ids (list[str] | Unset): IDs of files associated with this record
        file_modalities (list[ContentModality] | Unset): Modalities of files associated with this record
        annotation_aggregates (PartialExtendedLlmSpanRecordInputAnnotationAggregates | Unset): Annotation aggregate
            information keyed by template ID
        annotation_agreement (PartialExtendedLlmSpanRecordInputAnnotationAgreement | Unset): Annotation agreement scores
            keyed by template ID
        overall_annotation_agreement (float | None | Unset): Average annotation agreement across all templates in the
            queue
        annotation_queue_ids (list[str] | Unset): IDs of annotation queues this record is in
        fully_annotated (bool | None | Unset): Whether every field is annotated by every annotator in the queue
        annotation_status (AnnotationStatus | None | Unset): Annotation review status of the record
        annotated_members (list[str] | None | Unset): Emails of tracked queue members who rated the record
        assigned_to (list[str] | None | Unset): Emails of the annotators assigned the record in the annotation queue
        progress_message (str | Unset): Runner progress text written directly to CH span Default: ''.
        error_message (str | Unset): Runner error text written directly to CH span Default: ''.
        metric_info (None | PartialExtendedLlmSpanRecordInputMetricInfoType0 | Unset): Detailed information about the
            metrics associated with this trace or span
        files (None | PartialExtendedLlmSpanRecordInputFilesType0 | Unset): File metadata keyed by file ID for files
            associated with this record
        parent_id (None | Unset | UUID): Galileo ID of the parent of this span
        is_complete (bool | Unset): Whether the parent trace is complete or not Default: True.
        step_number (int | None | Unset): Topological step number of the span.
        tools (list[PartialExtendedLlmSpanRecordInputToolsType0Item] | None | Unset): List of available tools passed to
            the LLM on invocation.
        events (list[ImageGenerationEvent | InternalToolCall | MCPApprovalRequestEvent | MCPCallEvent |
            MCPListToolsEvent | MessageEvent | ReasoningEvent | WebSearchCallEvent] | None | Unset): List of reasoning,
            internal tool call, or MCP events that occurred during the LLM span.
        model (None | str | Unset): Model used for this span.
        provider (None | str | Unset): Provider used for this span.
        temperature (float | None | Unset): Temperature used for generation.
        finish_reason (None | str | Unset): Reason for finishing.
    """

    type_: Literal["llm"] | Unset = "llm"
    input_: list[MessageInput] | Unset = UNSET
    redacted_input: list[MessageInput] | None | Unset = UNSET
    output: MessageInput | Unset = UNSET
    redacted_output: MessageInput | None | Unset = UNSET
    name: str | Unset = ""
    created_at: datetime.datetime | Unset = UNSET
    user_metadata: PartialExtendedLlmSpanRecordInputUserMetadata | Unset = UNSET
    tags: list[str] | Unset = UNSET
    status_code: int | None | Unset = UNSET
    metrics: LlmMetrics | Unset = UNSET
    external_id: None | str | Unset = UNSET
    dataset_input: None | str | Unset = UNSET
    dataset_output: None | str | Unset = UNSET
    dataset_metadata: PartialExtendedLlmSpanRecordInputDatasetMetadata | Unset = UNSET
    id: None | Unset | UUID = UNSET
    session_id: None | Unset | UUID = UNSET
    trace_id: None | str | Unset = UNSET
    project_id: None | Unset | UUID = UNSET
    run_id: None | Unset | UUID = UNSET
    updated_at: datetime.datetime | None | Unset = UNSET
    has_children: bool | None | Unset = UNSET
    metrics_batch_id: None | str | Unset = UNSET
    session_batch_id: None | str | Unset = UNSET
    feedback_rating_info: PartialExtendedLlmSpanRecordInputFeedbackRatingInfo | Unset = UNSET
    annotations: PartialExtendedLlmSpanRecordInputAnnotations | Unset = UNSET
    file_ids: list[str] | Unset = UNSET
    file_modalities: list[ContentModality] | Unset = UNSET
    annotation_aggregates: PartialExtendedLlmSpanRecordInputAnnotationAggregates | Unset = UNSET
    annotation_agreement: PartialExtendedLlmSpanRecordInputAnnotationAgreement | Unset = UNSET
    overall_annotation_agreement: float | None | Unset = UNSET
    annotation_queue_ids: list[str] | Unset = UNSET
    fully_annotated: bool | None | Unset = UNSET
    annotation_status: AnnotationStatus | None | Unset = UNSET
    annotated_members: list[str] | None | Unset = UNSET
    assigned_to: list[str] | None | Unset = UNSET
    progress_message: str | Unset = ""
    error_message: str | Unset = ""
    metric_info: None | PartialExtendedLlmSpanRecordInputMetricInfoType0 | Unset = UNSET
    files: None | PartialExtendedLlmSpanRecordInputFilesType0 | Unset = UNSET
    parent_id: None | Unset | UUID = UNSET
    is_complete: bool | Unset = True
    step_number: int | None | Unset = UNSET
    tools: list[PartialExtendedLlmSpanRecordInputToolsType0Item] | None | Unset = UNSET
    events: (
        list[
            ImageGenerationEvent
            | InternalToolCall
            | MCPApprovalRequestEvent
            | MCPCallEvent
            | MCPListToolsEvent
            | MessageEvent
            | ReasoningEvent
            | WebSearchCallEvent
        ]
        | None
        | Unset
    ) = UNSET
    model: None | str | Unset = UNSET
    provider: None | str | Unset = UNSET
    temperature: float | None | Unset = UNSET
    finish_reason: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.image_generation_event import ImageGenerationEvent
        from ..models.internal_tool_call import InternalToolCall
        from ..models.mcp_call_event import MCPCallEvent
        from ..models.mcp_list_tools_event import MCPListToolsEvent
        from ..models.message_event import MessageEvent
        from ..models.message_input import MessageInput
        from ..models.partial_extended_llm_span_record_input_files_type_0 import (
            PartialExtendedLlmSpanRecordInputFilesType0,
        )
        from ..models.partial_extended_llm_span_record_input_metric_info_type_0 import (
            PartialExtendedLlmSpanRecordInputMetricInfoType0,
        )
        from ..models.reasoning_event import ReasoningEvent
        from ..models.web_search_call_event import WebSearchCallEvent

        type_ = self.type_

        input_: list[dict[str, Any]] | Unset = UNSET
        if not isinstance(self.input_, Unset):
            input_ = []
            for input_item_data in self.input_:
                input_item = input_item_data.to_dict()
                input_.append(input_item)

        redacted_input: list[dict[str, Any]] | None | Unset
        if isinstance(self.redacted_input, Unset):
            redacted_input = UNSET
        elif isinstance(self.redacted_input, list):
            redacted_input = []
            for redacted_input_type_0_item_data in self.redacted_input:
                redacted_input_type_0_item = redacted_input_type_0_item_data.to_dict()
                redacted_input.append(redacted_input_type_0_item)

        else:
            redacted_input = self.redacted_input

        output: dict[str, Any] | Unset = UNSET
        if not isinstance(self.output, Unset):
            output = self.output.to_dict()

        redacted_output: dict[str, Any] | None | Unset
        if isinstance(self.redacted_output, Unset):
            redacted_output = UNSET
        elif isinstance(self.redacted_output, MessageInput):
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
        elif isinstance(self.metric_info, PartialExtendedLlmSpanRecordInputMetricInfoType0):
            metric_info = self.metric_info.to_dict()
        else:
            metric_info = self.metric_info

        files: dict[str, Any] | None | Unset
        if isinstance(self.files, Unset):
            files = UNSET
        elif isinstance(self.files, PartialExtendedLlmSpanRecordInputFilesType0):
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

        tools: list[dict[str, Any]] | None | Unset
        if isinstance(self.tools, Unset):
            tools = UNSET
        elif isinstance(self.tools, list):
            tools = []
            for tools_type_0_item_data in self.tools:
                tools_type_0_item = tools_type_0_item_data.to_dict()
                tools.append(tools_type_0_item)

        else:
            tools = self.tools

        events: list[dict[str, Any]] | None | Unset
        if isinstance(self.events, Unset):
            events = UNSET
        elif isinstance(self.events, list):
            events = []
            for events_type_0_item_data in self.events:
                events_type_0_item: dict[str, Any]
                if isinstance(events_type_0_item_data, MessageEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, ReasoningEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, InternalToolCall):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, WebSearchCallEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, ImageGenerationEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, MCPCallEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                elif isinstance(events_type_0_item_data, MCPListToolsEvent):
                    events_type_0_item = events_type_0_item_data.to_dict()
                else:
                    events_type_0_item = events_type_0_item_data.to_dict()

                events.append(events_type_0_item)

        else:
            events = self.events

        model: None | str | Unset
        if isinstance(self.model, Unset):
            model = UNSET
        else:
            model = self.model

        provider: None | str | Unset
        if isinstance(self.provider, Unset):
            provider = UNSET
        else:
            provider = self.provider

        temperature: float | None | Unset
        if isinstance(self.temperature, Unset):
            temperature = UNSET
        else:
            temperature = self.temperature

        finish_reason: None | str | Unset
        if isinstance(self.finish_reason, Unset):
            finish_reason = UNSET
        else:
            finish_reason = self.finish_reason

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
        if tools is not UNSET:
            field_dict["tools"] = tools
        if events is not UNSET:
            field_dict["events"] = events
        if model is not UNSET:
            field_dict["model"] = model
        if provider is not UNSET:
            field_dict["provider"] = provider
        if temperature is not UNSET:
            field_dict["temperature"] = temperature
        if finish_reason is not UNSET:
            field_dict["finish_reason"] = finish_reason

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.image_generation_event import ImageGenerationEvent
        from ..models.internal_tool_call import InternalToolCall
        from ..models.llm_metrics import LlmMetrics
        from ..models.mcp_approval_request_event import MCPApprovalRequestEvent
        from ..models.mcp_call_event import MCPCallEvent
        from ..models.mcp_list_tools_event import MCPListToolsEvent
        from ..models.message_event import MessageEvent
        from ..models.message_input import MessageInput
        from ..models.partial_extended_llm_span_record_input_annotation_aggregates import (
            PartialExtendedLlmSpanRecordInputAnnotationAggregates,
        )
        from ..models.partial_extended_llm_span_record_input_annotation_agreement import (
            PartialExtendedLlmSpanRecordInputAnnotationAgreement,
        )
        from ..models.partial_extended_llm_span_record_input_annotations import (
            PartialExtendedLlmSpanRecordInputAnnotations,
        )
        from ..models.partial_extended_llm_span_record_input_dataset_metadata import (
            PartialExtendedLlmSpanRecordInputDatasetMetadata,
        )
        from ..models.partial_extended_llm_span_record_input_feedback_rating_info import (
            PartialExtendedLlmSpanRecordInputFeedbackRatingInfo,
        )
        from ..models.partial_extended_llm_span_record_input_files_type_0 import (
            PartialExtendedLlmSpanRecordInputFilesType0,
        )
        from ..models.partial_extended_llm_span_record_input_metric_info_type_0 import (
            PartialExtendedLlmSpanRecordInputMetricInfoType0,
        )
        from ..models.partial_extended_llm_span_record_input_tools_type_0_item import (
            PartialExtendedLlmSpanRecordInputToolsType0Item,
        )
        from ..models.partial_extended_llm_span_record_input_user_metadata import (
            PartialExtendedLlmSpanRecordInputUserMetadata,
        )
        from ..models.reasoning_event import ReasoningEvent
        from ..models.web_search_call_event import WebSearchCallEvent

        d = dict(src_dict)
        type_ = cast(Literal["llm"] | Unset, d.pop("type", UNSET))
        if type_ != "llm" and not isinstance(type_, Unset):
            raise ValueError(f"type must match const 'llm', got '{type_}'")

        _input_ = d.pop("input", UNSET)
        input_: list[MessageInput] | Unset = UNSET
        if _input_ is not UNSET:
            input_ = []
            for input_item_data in _input_:
                input_item = MessageInput.from_dict(input_item_data)

                input_.append(input_item)

        def _parse_redacted_input(data: object) -> list[MessageInput] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                redacted_input_type_0 = []
                _redacted_input_type_0 = data
                for redacted_input_type_0_item_data in _redacted_input_type_0:
                    redacted_input_type_0_item = MessageInput.from_dict(redacted_input_type_0_item_data)

                    redacted_input_type_0.append(redacted_input_type_0_item)

                return redacted_input_type_0
            except:  # noqa: E722
                pass
            return cast(list[MessageInput] | None | Unset, data)

        redacted_input = _parse_redacted_input(d.pop("redacted_input", UNSET))

        _output = d.pop("output", UNSET)
        output: MessageInput | Unset
        if isinstance(_output, Unset):
            output = UNSET
        else:
            output = MessageInput.from_dict(_output)

        def _parse_redacted_output(data: object) -> MessageInput | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                redacted_output_type_0 = MessageInput.from_dict(data)

                return redacted_output_type_0
            except:  # noqa: E722
                pass
            return cast(MessageInput | None | Unset, data)

        redacted_output = _parse_redacted_output(d.pop("redacted_output", UNSET))

        name = d.pop("name", UNSET)

        _created_at = d.pop("created_at", UNSET)
        created_at: datetime.datetime | Unset
        if isinstance(_created_at, Unset):
            created_at = UNSET
        else:
            created_at = datetime.datetime.fromisoformat(_created_at)

        _user_metadata = d.pop("user_metadata", UNSET)
        user_metadata: PartialExtendedLlmSpanRecordInputUserMetadata | Unset
        if isinstance(_user_metadata, Unset):
            user_metadata = UNSET
        else:
            user_metadata = PartialExtendedLlmSpanRecordInputUserMetadata.from_dict(_user_metadata)

        tags = cast(list[str], d.pop("tags", UNSET))

        def _parse_status_code(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        status_code = _parse_status_code(d.pop("status_code", UNSET))

        _metrics = d.pop("metrics", UNSET)
        metrics: LlmMetrics | Unset
        if isinstance(_metrics, Unset):
            metrics = UNSET
        else:
            metrics = LlmMetrics.from_dict(_metrics)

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
        dataset_metadata: PartialExtendedLlmSpanRecordInputDatasetMetadata | Unset
        if isinstance(_dataset_metadata, Unset):
            dataset_metadata = UNSET
        else:
            dataset_metadata = PartialExtendedLlmSpanRecordInputDatasetMetadata.from_dict(_dataset_metadata)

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
        feedback_rating_info: PartialExtendedLlmSpanRecordInputFeedbackRatingInfo | Unset
        if isinstance(_feedback_rating_info, Unset):
            feedback_rating_info = UNSET
        else:
            feedback_rating_info = PartialExtendedLlmSpanRecordInputFeedbackRatingInfo.from_dict(_feedback_rating_info)

        _annotations = d.pop("annotations", UNSET)
        annotations: PartialExtendedLlmSpanRecordInputAnnotations | Unset
        if isinstance(_annotations, Unset):
            annotations = UNSET
        else:
            annotations = PartialExtendedLlmSpanRecordInputAnnotations.from_dict(_annotations)

        file_ids = cast(list[str], d.pop("file_ids", UNSET))

        _file_modalities = d.pop("file_modalities", UNSET)
        file_modalities: list[ContentModality] | Unset = UNSET
        if _file_modalities is not UNSET:
            file_modalities = []
            for file_modalities_item_data in _file_modalities:
                file_modalities_item = ContentModality(file_modalities_item_data)

                file_modalities.append(file_modalities_item)

        _annotation_aggregates = d.pop("annotation_aggregates", UNSET)
        annotation_aggregates: PartialExtendedLlmSpanRecordInputAnnotationAggregates | Unset
        if isinstance(_annotation_aggregates, Unset):
            annotation_aggregates = UNSET
        else:
            annotation_aggregates = PartialExtendedLlmSpanRecordInputAnnotationAggregates.from_dict(
                _annotation_aggregates
            )

        _annotation_agreement = d.pop("annotation_agreement", UNSET)
        annotation_agreement: PartialExtendedLlmSpanRecordInputAnnotationAgreement | Unset
        if isinstance(_annotation_agreement, Unset):
            annotation_agreement = UNSET
        else:
            annotation_agreement = PartialExtendedLlmSpanRecordInputAnnotationAgreement.from_dict(_annotation_agreement)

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

        def _parse_metric_info(data: object) -> None | PartialExtendedLlmSpanRecordInputMetricInfoType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                metric_info_type_0 = PartialExtendedLlmSpanRecordInputMetricInfoType0.from_dict(data)

                return metric_info_type_0
            except:  # noqa: E722
                pass
            return cast(None | PartialExtendedLlmSpanRecordInputMetricInfoType0 | Unset, data)

        metric_info = _parse_metric_info(d.pop("metric_info", UNSET))

        def _parse_files(data: object) -> None | PartialExtendedLlmSpanRecordInputFilesType0 | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                files_type_0 = PartialExtendedLlmSpanRecordInputFilesType0.from_dict(data)

                return files_type_0
            except:  # noqa: E722
                pass
            return cast(None | PartialExtendedLlmSpanRecordInputFilesType0 | Unset, data)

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

        def _parse_tools(data: object) -> list[PartialExtendedLlmSpanRecordInputToolsType0Item] | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                tools_type_0 = []
                _tools_type_0 = data
                for tools_type_0_item_data in _tools_type_0:
                    tools_type_0_item = PartialExtendedLlmSpanRecordInputToolsType0Item.from_dict(
                        tools_type_0_item_data
                    )

                    tools_type_0.append(tools_type_0_item)

                return tools_type_0
            except:  # noqa: E722
                pass
            return cast(list[PartialExtendedLlmSpanRecordInputToolsType0Item] | None | Unset, data)

        tools = _parse_tools(d.pop("tools", UNSET))

        def _parse_events(
            data: object,
        ) -> (
            list[
                ImageGenerationEvent
                | InternalToolCall
                | MCPApprovalRequestEvent
                | MCPCallEvent
                | MCPListToolsEvent
                | MessageEvent
                | ReasoningEvent
                | WebSearchCallEvent
            ]
            | None
            | Unset
        ):
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                events_type_0 = []
                _events_type_0 = data
                for events_type_0_item_data in _events_type_0:

                    def _parse_events_type_0_item(
                        data: object,
                    ) -> (
                        ImageGenerationEvent
                        | InternalToolCall
                        | MCPApprovalRequestEvent
                        | MCPCallEvent
                        | MCPListToolsEvent
                        | MessageEvent
                        | ReasoningEvent
                        | WebSearchCallEvent
                    ):
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_0 = MessageEvent.from_dict(data)

                            return events_type_0_item_type_0
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_1 = ReasoningEvent.from_dict(data)

                            return events_type_0_item_type_1
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_2 = InternalToolCall.from_dict(data)

                            return events_type_0_item_type_2
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_3 = WebSearchCallEvent.from_dict(data)

                            return events_type_0_item_type_3
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_4 = ImageGenerationEvent.from_dict(data)

                            return events_type_0_item_type_4
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_5 = MCPCallEvent.from_dict(data)

                            return events_type_0_item_type_5
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            events_type_0_item_type_6 = MCPListToolsEvent.from_dict(data)

                            return events_type_0_item_type_6
                        except:  # noqa: E722
                            pass
                        if not isinstance(data, dict):
                            raise TypeError()
                        events_type_0_item_type_7 = MCPApprovalRequestEvent.from_dict(data)

                        return events_type_0_item_type_7

                    events_type_0_item = _parse_events_type_0_item(events_type_0_item_data)

                    events_type_0.append(events_type_0_item)

                return events_type_0
            except:  # noqa: E722
                pass
            return cast(
                list[
                    ImageGenerationEvent
                    | InternalToolCall
                    | MCPApprovalRequestEvent
                    | MCPCallEvent
                    | MCPListToolsEvent
                    | MessageEvent
                    | ReasoningEvent
                    | WebSearchCallEvent
                ]
                | None
                | Unset,
                data,
            )

        events = _parse_events(d.pop("events", UNSET))

        def _parse_model(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        model = _parse_model(d.pop("model", UNSET))

        def _parse_provider(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        provider = _parse_provider(d.pop("provider", UNSET))

        def _parse_temperature(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        temperature = _parse_temperature(d.pop("temperature", UNSET))

        def _parse_finish_reason(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        finish_reason = _parse_finish_reason(d.pop("finish_reason", UNSET))

        partial_extended_llm_span_record_input = cls(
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
            tools=tools,
            events=events,
            model=model,
            provider=provider,
            temperature=temperature,
            finish_reason=finish_reason,
        )

        partial_extended_llm_span_record_input.additional_properties = d
        return partial_extended_llm_span_record_input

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
