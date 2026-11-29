from __future__ import annotations

from uuid import UUID

from pydantic import Field

from .forms import APIModel


class OptionResult(APIModel):
    option_id: UUID
    label: str
    count: int


class RatingResult(APIModel):
    value: int
    count: int


class QuestionResult(APIModel):
    question_id: UUID
    type: str
    title: str
    answered_count: int
    skipped_count: int
    options: list[OptionResult] | None = None
    average: float | None = None
    distribution: list[RatingResult] | None = None


class FormSummaryResponse(APIModel):
    total_submissions: int
    questions: list[QuestionResult] = Field(default_factory=list)
