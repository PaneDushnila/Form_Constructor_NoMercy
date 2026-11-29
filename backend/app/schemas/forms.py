from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    model_validator,
)


class APIModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FormCreateRequest(APIModel):
    title: str = Field(max_length=200)
    description: str = Field(default="", max_length=2_000)


class OptionInput(APIModel):
    id: UUID
    label: str = Field(max_length=200)


class QuestionInput(APIModel):
    id: UUID
    type: Literal["text", "single_choice", "multiple_choice", "rating"]
    title: str = Field(max_length=500)
    required: StrictBool = False
    options: list[OptionInput] = Field(default_factory=list, max_length=30)
    rating_min: StrictInt | None = None
    rating_max: StrictInt | None = None

    @model_validator(mode="after")
    def validate_type_fields(self) -> QuestionInput:
        is_choice = self.type in {"single_choice", "multiple_choice"}
        if not is_choice and self.options:
            raise ValueError("options are only valid for choice questions")
        if self.type == "rating":
            if self.rating_min is None or self.rating_max is None:
                raise ValueError("rating questions require both bounds")
            if not 0 <= self.rating_min < self.rating_max <= 10:
                raise ValueError("rating bounds must satisfy 0 <= min < max <= 10")
        elif self.rating_min is not None or self.rating_max is not None:
            raise ValueError("rating bounds are only valid for rating questions")
        option_ids = [option.id for option in self.options]
        if len(option_ids) != len(set(option_ids)):
            raise ValueError("option ids must be unique")
        return self


class FormUpdateRequest(APIModel):
    revision: StrictInt = Field(ge=1)
    title: str = Field(max_length=200)
    description: str = Field(default="", max_length=2_000)
    questions: list[QuestionInput] = Field(max_length=100)

    @model_validator(mode="after")
    def validate_question_ids(self) -> FormUpdateRequest:
        question_ids = [question.id for question in self.questions]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("question ids must be unique")

        option_ids = [
            option.id
            for question in self.questions
            for option in question.options
        ]
        if len(option_ids) != len(set(option_ids)):
            raise ValueError("option ids must be unique across the form")
        return self


class PublishRequest(APIModel):
    revision: StrictInt = Field(ge=1)


class QuestionOptionResponse(APIModel):
    id: UUID
    label: str


class QuestionResponse(APIModel):
    id: UUID
    type: Literal["text", "single_choice", "multiple_choice", "rating"]
    title: str
    required: bool
    position: int
    options: list[QuestionOptionResponse] = Field(default_factory=list)
    rating_min: int | None = None
    rating_max: int | None = None


class FormResponse(APIModel):
    id: UUID
    title: str
    description: str
    status: Literal["draft", "published"]
    revision: int
    slug: str | None
    public_path: str | None
    created_at: str
    updated_at: str
    published_at: str | None
    questions: list[QuestionResponse]


class FormListItem(APIModel):
    id: UUID
    title: str
    status: Literal["draft", "published"]
    revision: int
    created_at: str
    updated_at: str
    published_at: str | None
    public_path: str | None


class FormListResponse(APIModel):
    items: list[FormListItem]
    total: int
    limit: int
    offset: int


class PublishResponse(APIModel):
    id: UUID
    status: Literal["published"]
    revision: int
    slug: str
    public_path: str
    published_at: str
