from typing import Literal

from pydantic import BaseModel, Field

from ..domain.audit import Status

ChangeKind = Literal["worse", "improved", "added", "removed", "details"]
ComparisonFilter = Literal["all", "worse", "improved", "added", "removed", "details"]


class ChangedWorkstation(BaseModel):
    workstation_id: str
    department_before: str | None
    department_after: str | None
    status_before: Status | None
    status_after: Status | None
    target_os_before: str | None = None
    target_os_after: str | None = None
    kind: ChangeKind
    changed_fields: list[str]
    reasons_before: list[str]
    reasons_after: list[str]


class ComparisonQuery(BaseModel):
    kind: ComparisonFilter = "all"
    search: str = Field("", max_length=100)
    offset: int = Field(0, ge=0)
    limit: int = Field(25, ge=1, le=50)


class AuditComparison(BaseModel):
    audit_id: int
    source_id: int
    rules_version: int
    source_rules_version: int
    counts: dict[ChangeKind, int]
    unchanged: int
    matching: int
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    rows: list[ChangedWorkstation]
