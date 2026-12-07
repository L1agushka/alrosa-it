from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from .assistant import StrictModel

ConditionStatus = Literal["unknown", "verify", "confirmed"]


class Condition(StrictModel):
    status: ConditionStatus = "unknown"
    detail: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def confirmation_needs_detail(self):
        if self.status == "confirmed" and not self.detail:
            raise ValueError("Опишите, что проверили, прежде чем подтверждать условие")
        return self


class Conditions(StrictModel):
    target: Condition
    software: Condition
    workflows: Condition
    peripherals: Condition
    integrations: Condition


class ConditionsCommand(StrictModel):
    expected_revision: int = Field(ge=0)
    expected_audit_id: int | None = Field(gt=0)
    conditions: Conditions


class ConditionsRevision(StrictModel):
    model_config = ConfigDict(from_attributes=True)
    revision: int
    audit_id: int | None
    conditions: Conditions
    created_at: datetime


class ConditionsHistory(StrictModel):
    audit_id: int | None
    versions: list[ConditionsRevision]
