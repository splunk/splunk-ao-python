from __future__ import annotations

import datetime
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, Literal, TypeVar, cast
from uuid import UUID

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

if TYPE_CHECKING:
    from ..models.document_input import DocumentInput
    from ..models.feedback_aggregate import FeedbackAggregate
    from ..models.feedback_rating_db_input import FeedbackRatingDBInput
    from ..models.hallucination_segment import HallucinationSegment
    from ..models.metric_success_input_metadata_type_0 import MetricSuccessInputMetadataType0
    from ..models.segment import Segment


T = TypeVar("T", bound="MetricSuccessInput")


@_attrs_define
class MetricSuccessInput:
    """
    Attributes:
        value (bool | datetime.datetime | DocumentInput | FeedbackAggregate | FeedbackRatingDBInput | float |
            HallucinationSegment | int | list[bool | datetime.datetime | DocumentInput | FeedbackAggregate |
            FeedbackRatingDBInput | float | HallucinationSegment | int | None | Segment | str | UUID] | list[list[bool |
            datetime.datetime | DocumentInput | FeedbackAggregate | FeedbackRatingDBInput | float | HallucinationSegment |
            int | None | Segment | str | UUID]] | list[list[list[bool | datetime.datetime | DocumentInput |
            FeedbackAggregate | FeedbackRatingDBInput | float | HallucinationSegment | int | None | Segment | str | UUID]]]
            | None | Segment | str | UUID):
        status_type (Literal['success'] | Unset):  Default: 'success'.
        metric_key_alias (None | str | Unset):
        explanation (None | str | Unset):
        cost (float | None | Unset):
        model_alias (None | str | Unset):
        num_judges (int | None | Unset):
        multijudge_average (float | None | Unset):
        boolean_from_prob (bool | None | Unset): The Boolean verdict a probability-scored Evaluator's confidence
            implies. Additional to `value`, which keeps carrying the confidence itself. Absent on a rolled-up parent, which
            carries counts of its children's verdicts instead.
        input_tokens (int | None | Unset):
        output_tokens (int | None | Unset):
        total_tokens (int | None | Unset):
        batch_size (int | None | Unset): Number of questions the provider call that produced this value answered, 1 or
            more. Above 1, `cost` and the token counts are this metric's share of that call. Absent on rolled-up parents, on
            non-decision metrics, and on decision results written before batching.
        metadata (MetricSuccessInputMetadataType0 | None | Unset): Optional per-row context returned alongside the score
            by code-based scorers that return a (score, metadata) tuple. Sourced from the {metric_name}_metadata auxiliary
            key, which is stored as a JSON string in ClickHouse.
        display_value (None | str | Unset):
        rationale (None | str | Unset):
        value_description (None | str | Unset): The description of the answer that `value` names, written when the
            record is scored. Decision evaluators write it: the true or false criteria of a Boolean evaluator, the
            description of the category, or the description of the level. Sourced from the {metric_name}_value_description
            auxiliary key. Absent when that answer has none.
    """

    value: (
        bool
        | datetime.datetime
        | DocumentInput
        | FeedbackAggregate
        | FeedbackRatingDBInput
        | float
        | HallucinationSegment
        | int
        | list[
            bool
            | datetime.datetime
            | DocumentInput
            | FeedbackAggregate
            | FeedbackRatingDBInput
            | float
            | HallucinationSegment
            | int
            | None
            | Segment
            | str
            | UUID
        ]
        | list[
            list[
                bool
                | datetime.datetime
                | DocumentInput
                | FeedbackAggregate
                | FeedbackRatingDBInput
                | float
                | HallucinationSegment
                | int
                | None
                | Segment
                | str
                | UUID
            ]
        ]
        | list[
            list[
                list[
                    bool
                    | datetime.datetime
                    | DocumentInput
                    | FeedbackAggregate
                    | FeedbackRatingDBInput
                    | float
                    | HallucinationSegment
                    | int
                    | None
                    | Segment
                    | str
                    | UUID
                ]
            ]
        ]
        | None
        | Segment
        | str
        | UUID
    )
    status_type: Literal["success"] | Unset = "success"
    metric_key_alias: None | str | Unset = UNSET
    explanation: None | str | Unset = UNSET
    cost: float | None | Unset = UNSET
    model_alias: None | str | Unset = UNSET
    num_judges: int | None | Unset = UNSET
    multijudge_average: float | None | Unset = UNSET
    boolean_from_prob: bool | None | Unset = UNSET
    input_tokens: int | None | Unset = UNSET
    output_tokens: int | None | Unset = UNSET
    total_tokens: int | None | Unset = UNSET
    batch_size: int | None | Unset = UNSET
    metadata: MetricSuccessInputMetadataType0 | None | Unset = UNSET
    display_value: None | str | Unset = UNSET
    rationale: None | str | Unset = UNSET
    value_description: None | str | Unset = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)

    def to_dict(self) -> dict[str, Any]:
        from ..models.document_input import DocumentInput
        from ..models.feedback_aggregate import FeedbackAggregate
        from ..models.feedback_rating_db_input import FeedbackRatingDBInput
        from ..models.hallucination_segment import HallucinationSegment
        from ..models.metric_success_input_metadata_type_0 import MetricSuccessInputMetadataType0
        from ..models.segment import Segment

        value: (
            bool
            | dict[str, Any]
            | float
            | int
            | list[bool | dict[str, Any] | float | int | None | str]
            | list[list[bool | dict[str, Any] | float | int | None | str]]
            | list[list[list[bool | dict[str, Any] | float | int | None | str]]]
            | None
            | str
        )
        if isinstance(self.value, UUID):
            value = str(self.value)
        elif isinstance(self.value, datetime.datetime):
            value = self.value.isoformat()
        elif isinstance(self.value, Segment):
            value = self.value.to_dict()
        elif isinstance(self.value, HallucinationSegment):
            value = self.value.to_dict()
        elif isinstance(self.value, DocumentInput):
            value = self.value.to_dict()
        elif isinstance(self.value, FeedbackRatingDBInput):
            value = self.value.to_dict()
        elif isinstance(self.value, FeedbackAggregate):
            value = self.value.to_dict()
        elif isinstance(self.value, list):
            value = []
            for value_type_11_item_data in self.value:
                value_type_11_item: bool | dict[str, Any] | float | int | None | str
                if isinstance(value_type_11_item_data, UUID):
                    value_type_11_item = str(value_type_11_item_data)
                elif isinstance(value_type_11_item_data, datetime.datetime):
                    value_type_11_item = value_type_11_item_data.isoformat()
                elif isinstance(value_type_11_item_data, Segment):
                    value_type_11_item = value_type_11_item_data.to_dict()
                elif isinstance(value_type_11_item_data, HallucinationSegment):
                    value_type_11_item = value_type_11_item_data.to_dict()
                elif isinstance(value_type_11_item_data, DocumentInput):
                    value_type_11_item = value_type_11_item_data.to_dict()
                elif isinstance(value_type_11_item_data, FeedbackRatingDBInput):
                    value_type_11_item = value_type_11_item_data.to_dict()
                elif isinstance(value_type_11_item_data, FeedbackAggregate):
                    value_type_11_item = value_type_11_item_data.to_dict()
                else:
                    value_type_11_item = value_type_11_item_data
                value.append(value_type_11_item)

        elif isinstance(self.value, list):
            value = []
            for value_type_12_item_data in self.value:
                value_type_12_item = []
                for value_type_12_item_item_data in value_type_12_item_data:
                    value_type_12_item_item: bool | dict[str, Any] | float | int | None | str
                    if isinstance(value_type_12_item_item_data, UUID):
                        value_type_12_item_item = str(value_type_12_item_item_data)
                    elif isinstance(value_type_12_item_item_data, datetime.datetime):
                        value_type_12_item_item = value_type_12_item_item_data.isoformat()
                    elif isinstance(value_type_12_item_item_data, Segment):
                        value_type_12_item_item = value_type_12_item_item_data.to_dict()
                    elif isinstance(value_type_12_item_item_data, HallucinationSegment):
                        value_type_12_item_item = value_type_12_item_item_data.to_dict()
                    elif isinstance(value_type_12_item_item_data, DocumentInput):
                        value_type_12_item_item = value_type_12_item_item_data.to_dict()
                    elif isinstance(value_type_12_item_item_data, FeedbackRatingDBInput):
                        value_type_12_item_item = value_type_12_item_item_data.to_dict()
                    elif isinstance(value_type_12_item_item_data, FeedbackAggregate):
                        value_type_12_item_item = value_type_12_item_item_data.to_dict()
                    else:
                        value_type_12_item_item = value_type_12_item_item_data
                    value_type_12_item.append(value_type_12_item_item)

                value.append(value_type_12_item)

        elif isinstance(self.value, list):
            value = []
            for value_type_13_item_data in self.value:
                value_type_13_item = []
                for value_type_13_item_item_data in value_type_13_item_data:
                    value_type_13_item_item = []
                    for value_type_13_item_item_item_data in value_type_13_item_item_data:
                        value_type_13_item_item_item: bool | dict[str, Any] | float | int | None | str
                        if isinstance(value_type_13_item_item_item_data, UUID):
                            value_type_13_item_item_item = str(value_type_13_item_item_item_data)
                        elif isinstance(value_type_13_item_item_item_data, datetime.datetime):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.isoformat()
                        elif isinstance(value_type_13_item_item_item_data, Segment):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.to_dict()
                        elif isinstance(value_type_13_item_item_item_data, HallucinationSegment):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.to_dict()
                        elif isinstance(value_type_13_item_item_item_data, DocumentInput):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.to_dict()
                        elif isinstance(value_type_13_item_item_item_data, FeedbackRatingDBInput):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.to_dict()
                        elif isinstance(value_type_13_item_item_item_data, FeedbackAggregate):
                            value_type_13_item_item_item = value_type_13_item_item_item_data.to_dict()
                        else:
                            value_type_13_item_item_item = value_type_13_item_item_item_data
                        value_type_13_item_item.append(value_type_13_item_item_item)

                    value_type_13_item.append(value_type_13_item_item)

                value.append(value_type_13_item)

        else:
            value = self.value

        status_type = self.status_type

        metric_key_alias: None | str | Unset
        if isinstance(self.metric_key_alias, Unset):
            metric_key_alias = UNSET
        else:
            metric_key_alias = self.metric_key_alias

        explanation: None | str | Unset
        if isinstance(self.explanation, Unset):
            explanation = UNSET
        else:
            explanation = self.explanation

        cost: float | None | Unset
        if isinstance(self.cost, Unset):
            cost = UNSET
        else:
            cost = self.cost

        model_alias: None | str | Unset
        if isinstance(self.model_alias, Unset):
            model_alias = UNSET
        else:
            model_alias = self.model_alias

        num_judges: int | None | Unset
        if isinstance(self.num_judges, Unset):
            num_judges = UNSET
        else:
            num_judges = self.num_judges

        multijudge_average: float | None | Unset
        if isinstance(self.multijudge_average, Unset):
            multijudge_average = UNSET
        else:
            multijudge_average = self.multijudge_average

        boolean_from_prob: bool | None | Unset
        if isinstance(self.boolean_from_prob, Unset):
            boolean_from_prob = UNSET
        else:
            boolean_from_prob = self.boolean_from_prob

        input_tokens: int | None | Unset
        if isinstance(self.input_tokens, Unset):
            input_tokens = UNSET
        else:
            input_tokens = self.input_tokens

        output_tokens: int | None | Unset
        if isinstance(self.output_tokens, Unset):
            output_tokens = UNSET
        else:
            output_tokens = self.output_tokens

        total_tokens: int | None | Unset
        if isinstance(self.total_tokens, Unset):
            total_tokens = UNSET
        else:
            total_tokens = self.total_tokens

        batch_size: int | None | Unset
        if isinstance(self.batch_size, Unset):
            batch_size = UNSET
        else:
            batch_size = self.batch_size

        metadata: dict[str, Any] | None | Unset
        if isinstance(self.metadata, Unset):
            metadata = UNSET
        elif isinstance(self.metadata, MetricSuccessInputMetadataType0):
            metadata = self.metadata.to_dict()
        else:
            metadata = self.metadata

        display_value: None | str | Unset
        if isinstance(self.display_value, Unset):
            display_value = UNSET
        else:
            display_value = self.display_value

        rationale: None | str | Unset
        if isinstance(self.rationale, Unset):
            rationale = UNSET
        else:
            rationale = self.rationale

        value_description: None | str | Unset
        if isinstance(self.value_description, Unset):
            value_description = UNSET
        else:
            value_description = self.value_description

        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({"value": value})
        if status_type is not UNSET:
            field_dict["status_type"] = status_type
        if metric_key_alias is not UNSET:
            field_dict["metric_key_alias"] = metric_key_alias
        if explanation is not UNSET:
            field_dict["explanation"] = explanation
        if cost is not UNSET:
            field_dict["cost"] = cost
        if model_alias is not UNSET:
            field_dict["model_alias"] = model_alias
        if num_judges is not UNSET:
            field_dict["num_judges"] = num_judges
        if multijudge_average is not UNSET:
            field_dict["multijudge_average"] = multijudge_average
        if boolean_from_prob is not UNSET:
            field_dict["boolean_from_prob"] = boolean_from_prob
        if input_tokens is not UNSET:
            field_dict["input_tokens"] = input_tokens
        if output_tokens is not UNSET:
            field_dict["output_tokens"] = output_tokens
        if total_tokens is not UNSET:
            field_dict["total_tokens"] = total_tokens
        if batch_size is not UNSET:
            field_dict["batch_size"] = batch_size
        if metadata is not UNSET:
            field_dict["metadata"] = metadata
        if display_value is not UNSET:
            field_dict["display_value"] = display_value
        if rationale is not UNSET:
            field_dict["rationale"] = rationale
        if value_description is not UNSET:
            field_dict["value_description"] = value_description

        return field_dict

    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.document_input import DocumentInput
        from ..models.feedback_aggregate import FeedbackAggregate
        from ..models.feedback_rating_db_input import FeedbackRatingDBInput
        from ..models.hallucination_segment import HallucinationSegment
        from ..models.metric_success_input_metadata_type_0 import MetricSuccessInputMetadataType0
        from ..models.segment import Segment

        d = dict(src_dict)

        def _parse_value(
            data: object,
        ) -> (
            bool
            | datetime.datetime
            | DocumentInput
            | FeedbackAggregate
            | FeedbackRatingDBInput
            | float
            | HallucinationSegment
            | int
            | list[
                bool
                | datetime.datetime
                | DocumentInput
                | FeedbackAggregate
                | FeedbackRatingDBInput
                | float
                | HallucinationSegment
                | int
                | None
                | Segment
                | str
                | UUID
            ]
            | list[
                list[
                    bool
                    | datetime.datetime
                    | DocumentInput
                    | FeedbackAggregate
                    | FeedbackRatingDBInput
                    | float
                    | HallucinationSegment
                    | int
                    | None
                    | Segment
                    | str
                    | UUID
                ]
            ]
            | list[
                list[
                    list[
                        bool
                        | datetime.datetime
                        | DocumentInput
                        | FeedbackAggregate
                        | FeedbackRatingDBInput
                        | float
                        | HallucinationSegment
                        | int
                        | None
                        | Segment
                        | str
                        | UUID
                    ]
                ]
            ]
            | None
            | Segment
            | str
            | UUID
        ):
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                value_type_4 = UUID(data)

                return value_type_4
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, str):
                    raise TypeError()
                value_type_5 = datetime.datetime.fromisoformat(data)

                return value_type_5
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                value_type_6 = Segment.from_dict(data)

                return value_type_6
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                value_type_7 = HallucinationSegment.from_dict(data)

                return value_type_7
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                value_type_8 = DocumentInput.from_dict(data)

                return value_type_8
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                value_type_9 = FeedbackRatingDBInput.from_dict(data)

                return value_type_9
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                value_type_10 = FeedbackAggregate.from_dict(data)

                return value_type_10
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, list):
                    raise TypeError()
                value_type_11 = []
                _value_type_11 = data
                for value_type_11_item_data in _value_type_11:

                    def _parse_value_type_11_item(
                        data: object,
                    ) -> (
                        bool
                        | datetime.datetime
                        | DocumentInput
                        | FeedbackAggregate
                        | FeedbackRatingDBInput
                        | float
                        | HallucinationSegment
                        | int
                        | None
                        | Segment
                        | str
                        | UUID
                    ):
                        if data is None:
                            return data
                        try:
                            if not isinstance(data, str):
                                raise TypeError()
                            value_type_11_item_type_4 = UUID(data)

                            return value_type_11_item_type_4
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, str):
                                raise TypeError()
                            value_type_11_item_type_5 = datetime.datetime.fromisoformat(data)

                            return value_type_11_item_type_5
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            value_type_11_item_type_6 = Segment.from_dict(data)

                            return value_type_11_item_type_6
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            value_type_11_item_type_7 = HallucinationSegment.from_dict(data)

                            return value_type_11_item_type_7
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            value_type_11_item_type_8 = DocumentInput.from_dict(data)

                            return value_type_11_item_type_8
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            value_type_11_item_type_9 = FeedbackRatingDBInput.from_dict(data)

                            return value_type_11_item_type_9
                        except:  # noqa: E722
                            pass
                        try:
                            if not isinstance(data, dict):
                                raise TypeError()
                            value_type_11_item_type_10 = FeedbackAggregate.from_dict(data)

                            return value_type_11_item_type_10
                        except:  # noqa: E722
                            pass
                        return cast(
                            bool
                            | datetime.datetime
                            | DocumentInput
                            | FeedbackAggregate
                            | FeedbackRatingDBInput
                            | float
                            | HallucinationSegment
                            | int
                            | None
                            | Segment
                            | str
                            | UUID,
                            data,
                        )

                    value_type_11_item = _parse_value_type_11_item(value_type_11_item_data)

                    value_type_11.append(value_type_11_item)

                return value_type_11
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, list):
                    raise TypeError()
                value_type_12 = []
                _value_type_12 = data
                for value_type_12_item_data in _value_type_12:
                    value_type_12_item = []
                    _value_type_12_item = value_type_12_item_data
                    for value_type_12_item_item_data in _value_type_12_item:

                        def _parse_value_type_12_item_item(
                            data: object,
                        ) -> (
                            bool
                            | datetime.datetime
                            | DocumentInput
                            | FeedbackAggregate
                            | FeedbackRatingDBInput
                            | float
                            | HallucinationSegment
                            | int
                            | None
                            | Segment
                            | str
                            | UUID
                        ):
                            if data is None:
                                return data
                            try:
                                if not isinstance(data, str):
                                    raise TypeError()
                                value_type_12_item_item_type_4 = UUID(data)

                                return value_type_12_item_item_type_4
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, str):
                                    raise TypeError()
                                value_type_12_item_item_type_5 = datetime.datetime.fromisoformat(data)

                                return value_type_12_item_item_type_5
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, dict):
                                    raise TypeError()
                                value_type_12_item_item_type_6 = Segment.from_dict(data)

                                return value_type_12_item_item_type_6
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, dict):
                                    raise TypeError()
                                value_type_12_item_item_type_7 = HallucinationSegment.from_dict(data)

                                return value_type_12_item_item_type_7
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, dict):
                                    raise TypeError()
                                value_type_12_item_item_type_8 = DocumentInput.from_dict(data)

                                return value_type_12_item_item_type_8
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, dict):
                                    raise TypeError()
                                value_type_12_item_item_type_9 = FeedbackRatingDBInput.from_dict(data)

                                return value_type_12_item_item_type_9
                            except:  # noqa: E722
                                pass
                            try:
                                if not isinstance(data, dict):
                                    raise TypeError()
                                value_type_12_item_item_type_10 = FeedbackAggregate.from_dict(data)

                                return value_type_12_item_item_type_10
                            except:  # noqa: E722
                                pass
                            return cast(
                                bool
                                | datetime.datetime
                                | DocumentInput
                                | FeedbackAggregate
                                | FeedbackRatingDBInput
                                | float
                                | HallucinationSegment
                                | int
                                | None
                                | Segment
                                | str
                                | UUID,
                                data,
                            )

                        value_type_12_item_item = _parse_value_type_12_item_item(value_type_12_item_item_data)

                        value_type_12_item.append(value_type_12_item_item)

                    value_type_12.append(value_type_12_item)

                return value_type_12
            except:  # noqa: E722
                pass
            try:
                if not isinstance(data, list):
                    raise TypeError()
                value_type_13 = []
                _value_type_13 = data
                for value_type_13_item_data in _value_type_13:
                    value_type_13_item = []
                    _value_type_13_item = value_type_13_item_data
                    for value_type_13_item_item_data in _value_type_13_item:
                        value_type_13_item_item = []
                        _value_type_13_item_item = value_type_13_item_item_data
                        for value_type_13_item_item_item_data in _value_type_13_item_item:

                            def _parse_value_type_13_item_item_item(
                                data: object,
                            ) -> (
                                bool
                                | datetime.datetime
                                | DocumentInput
                                | FeedbackAggregate
                                | FeedbackRatingDBInput
                                | float
                                | HallucinationSegment
                                | int
                                | None
                                | Segment
                                | str
                                | UUID
                            ):
                                if data is None:
                                    return data
                                try:
                                    if not isinstance(data, str):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_4 = UUID(data)

                                    return value_type_13_item_item_item_type_4
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, str):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_5 = datetime.datetime.fromisoformat(data)

                                    return value_type_13_item_item_item_type_5
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, dict):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_6 = Segment.from_dict(data)

                                    return value_type_13_item_item_item_type_6
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, dict):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_7 = HallucinationSegment.from_dict(data)

                                    return value_type_13_item_item_item_type_7
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, dict):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_8 = DocumentInput.from_dict(data)

                                    return value_type_13_item_item_item_type_8
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, dict):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_9 = FeedbackRatingDBInput.from_dict(data)

                                    return value_type_13_item_item_item_type_9
                                except:  # noqa: E722
                                    pass
                                try:
                                    if not isinstance(data, dict):
                                        raise TypeError()
                                    value_type_13_item_item_item_type_10 = FeedbackAggregate.from_dict(data)

                                    return value_type_13_item_item_item_type_10
                                except:  # noqa: E722
                                    pass
                                return cast(
                                    bool
                                    | datetime.datetime
                                    | DocumentInput
                                    | FeedbackAggregate
                                    | FeedbackRatingDBInput
                                    | float
                                    | HallucinationSegment
                                    | int
                                    | None
                                    | Segment
                                    | str
                                    | UUID,
                                    data,
                                )

                            value_type_13_item_item_item = _parse_value_type_13_item_item_item(
                                value_type_13_item_item_item_data
                            )

                            value_type_13_item_item.append(value_type_13_item_item_item)

                        value_type_13_item.append(value_type_13_item_item)

                    value_type_13.append(value_type_13_item)

                return value_type_13
            except:  # noqa: E722
                pass
            return cast(
                bool
                | datetime.datetime
                | DocumentInput
                | FeedbackAggregate
                | FeedbackRatingDBInput
                | float
                | HallucinationSegment
                | int
                | list[
                    bool
                    | datetime.datetime
                    | DocumentInput
                    | FeedbackAggregate
                    | FeedbackRatingDBInput
                    | float
                    | HallucinationSegment
                    | int
                    | None
                    | Segment
                    | str
                    | UUID
                ]
                | list[
                    list[
                        bool
                        | datetime.datetime
                        | DocumentInput
                        | FeedbackAggregate
                        | FeedbackRatingDBInput
                        | float
                        | HallucinationSegment
                        | int
                        | None
                        | Segment
                        | str
                        | UUID
                    ]
                ]
                | list[
                    list[
                        list[
                            bool
                            | datetime.datetime
                            | DocumentInput
                            | FeedbackAggregate
                            | FeedbackRatingDBInput
                            | float
                            | HallucinationSegment
                            | int
                            | None
                            | Segment
                            | str
                            | UUID
                        ]
                    ]
                ]
                | None
                | Segment
                | str
                | UUID,
                data,
            )

        value = _parse_value(d.pop("value"))

        status_type = cast(Literal["success"] | Unset, d.pop("status_type", UNSET))
        if status_type != "success" and not isinstance(status_type, Unset):
            raise ValueError(f"status_type must match const 'success', got '{status_type}'")

        def _parse_metric_key_alias(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        metric_key_alias = _parse_metric_key_alias(d.pop("metric_key_alias", UNSET))

        def _parse_explanation(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        explanation = _parse_explanation(d.pop("explanation", UNSET))

        def _parse_cost(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        cost = _parse_cost(d.pop("cost", UNSET))

        def _parse_model_alias(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        model_alias = _parse_model_alias(d.pop("model_alias", UNSET))

        def _parse_num_judges(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        num_judges = _parse_num_judges(d.pop("num_judges", UNSET))

        def _parse_multijudge_average(data: object) -> float | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(float | None | Unset, data)

        multijudge_average = _parse_multijudge_average(d.pop("multijudge_average", UNSET))

        def _parse_boolean_from_prob(data: object) -> bool | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(bool | None | Unset, data)

        boolean_from_prob = _parse_boolean_from_prob(d.pop("boolean_from_prob", UNSET))

        def _parse_input_tokens(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        input_tokens = _parse_input_tokens(d.pop("input_tokens", UNSET))

        def _parse_output_tokens(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        output_tokens = _parse_output_tokens(d.pop("output_tokens", UNSET))

        def _parse_total_tokens(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        total_tokens = _parse_total_tokens(d.pop("total_tokens", UNSET))

        def _parse_batch_size(data: object) -> int | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(int | None | Unset, data)

        batch_size = _parse_batch_size(d.pop("batch_size", UNSET))

        def _parse_metadata(data: object) -> MetricSuccessInputMetadataType0 | None | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                metadata_type_0 = MetricSuccessInputMetadataType0.from_dict(data)

                return metadata_type_0
            except:  # noqa: E722
                pass
            return cast(MetricSuccessInputMetadataType0 | None | Unset, data)

        metadata = _parse_metadata(d.pop("metadata", UNSET))

        def _parse_display_value(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        display_value = _parse_display_value(d.pop("display_value", UNSET))

        def _parse_rationale(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        rationale = _parse_rationale(d.pop("rationale", UNSET))

        def _parse_value_description(data: object) -> None | str | Unset:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(None | str | Unset, data)

        value_description = _parse_value_description(d.pop("value_description", UNSET))

        metric_success_input = cls(
            value=value,
            status_type=status_type,
            metric_key_alias=metric_key_alias,
            explanation=explanation,
            cost=cost,
            model_alias=model_alias,
            num_judges=num_judges,
            multijudge_average=multijudge_average,
            boolean_from_prob=boolean_from_prob,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            batch_size=batch_size,
            metadata=metadata,
            display_value=display_value,
            rationale=rationale,
            value_description=value_description,
        )

        metric_success_input.additional_properties = d
        return metric_success_input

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
