from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, StrictInt, field_validator, model_validator

from .flow import FormFlow
from .forms import APIModel, QuestionResponse


class PublicFormResponse(APIModel):
    id: UUID
    title: str
    description: str
    one_response_per_browser: bool
    collection_status: Literal["open", "closed"] | None = None
    questions: list[QuestionResponse]
    flow: FormFlow = Field(default_factory=FormFlow)
    already_submitted: bool = False


class SubmissionAnswerInput(APIModel):
    question_id: UUID
    text_value: str | None = Field(default=None, max_length=5_000)
    option_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=30)
    rating_value: StrictInt | None = None

    @field_validator("text_value")
    @classmethod
    def validate_nonempty_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("text answer must not be blank")
        return value

    @model_validator(mode="after")
    def validate_one_value(self) -> SubmissionAnswerInput:
        values = (self.text_value, self.option_ids, self.rating_value)
        if sum(value is not None for value in values) != 1:
            raise ValueError("exactly one answer value must be provided")
        if self.option_ids is not None and len(self.option_ids) != len(
            set(self.option_ids)
        ):
            raise ValueError("option ids must be unique")
        return self


class SubmissionCreateRequest(APIModel):
    respondent_name: str | None = Field(default=None, max_length=120)
    answers: list[SubmissionAnswerInput] = Field(max_length=100)

    @field_validator("respondent_name")
    @classmethod
    def normalize_respondent_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        return normalized or None


class SubmissionCreateResponse(APIModel):
    id: UUID
    submitted_at: str


class SubmissionListItem(APIModel):
    id: UUID
    submitted_at: str
    respondent_name: str | None = None
    text_preview: str | None = None


class SubmissionListResponse(APIModel):
    items: list[SubmissionListItem]
    total: int
    limit: int
    offset: int


class SubmissionAnswerResponse(APIModel):
    question_id: UUID
    question_title: str
    question_type: str
    text_value: str | None = None
    rating_value: int | None = None
    options: list[dict[str, str]] = Field(default_factory=list)


class SubmissionDetailResponse(APIModel):
    id: UUID
    submitted_at: str
    respondent_name: str | None = None
    answers: list[SubmissionAnswerResponse]
