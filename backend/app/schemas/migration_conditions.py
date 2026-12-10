from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from .assistant import PlanProposal, StrictModel

ConditionStatus = Literal["unknown", "verify", "confirmed"]


class Condition(StrictModel):
    status: ConditionStatus = "unknown"
    detail: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def confirmation_needs_detail(self):
        if self.status == "confirmed" and not self.detail:
            raise ValueError("Опишите, что проверили, прежде чем подтверждать условие")
        return self


class Step(StrictModel):
    id: str = Field(min_length=1, max_length=40, pattern=r'^[a-zA-Z0-9_-]+$')
    title: str = Field(min_length=1, max_length=120)
    owner: str = Field(default="", max_length=100)
    criteria: str = Field(default="", max_length=280)
    status: Literal["planned", "working", "done"] = "planned"


class Conditions(StrictModel):
    target: Condition
    software: Condition
    workflows: Condition
    peripherals: Condition
    integrations: Condition
    steps: list[Step] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def unique_steps(self):
        if len({step.id for step in self.steps}) != len(self.steps):
            raise ValueError("Номера шагов должны различаться")
        return self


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


class PlanConfirmation(StrictModel):
    expected_revision: int = Field(ge=0)
    expected_audit_id: int = Field(gt=0)


class PlanReceipt(StrictModel):
    audit_id: int
    revision: int
    previous_revision: int
    proposal: PlanProposal
