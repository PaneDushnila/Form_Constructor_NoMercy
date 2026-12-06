from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator


class FlowModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FlowPosition(FlowModel):
    x: float = Field(ge=-20_000, le=20_000)
    y: float = Field(ge=-20_000, le=20_000)


class FlowRule(FlowModel):
    id: UUID
    kind: Literal["option", "rating_eq", "rating_gte", "rating_lte"]
    target: UUID | Literal["end"]
    option_id: UUID | None = None
    rating_value: StrictInt | None = None

    @model_validator(mode="after")
    def validate_condition(self) -> FlowRule:
        if self.kind == "option":
            if self.option_id is None or self.rating_value is not None:
                raise ValueError("option rules require only option_id")
        elif self.rating_value is None or self.option_id is not None:
            raise ValueError("rating rules require only rating_value")
        return self


class FlowStep(FlowModel):
    source: UUID
    # Without a matching rule or a default target, the survey ends.
    default_target: UUID | Literal["end"] | None = None
    rules: list[FlowRule] = Field(default_factory=list, max_length=30)


class FormFlow(FlowModel):
    steps: list[FlowStep] = Field(default_factory=list, max_length=100)
    layout: dict[UUID, FlowPosition] = Field(default_factory=dict, max_length=100)
