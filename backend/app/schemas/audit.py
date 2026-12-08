from typing import Literal
"""
Схемы для аудитов: сессии, рабочие места, оценки, блокеры.
"""
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field

from ..models.enums import AssessmentStatus, BlockerSeverity
from .common import ORMModel
from ..domain.audit import Status


# ─────────────── AssessmentBlocker ───────────────
class AssessmentBlockerRead(ORMModel):
    id: int
    software_id: int | None = None
    severity: BlockerSeverity
    message: str


# ─────────────── Assessment ───────────────
class AssessmentRead(ORMModel):
    id: int
    target_os_name: str | None = None
    status: AssessmentStatus
    wave: int
    score: float | None = None
    hardware_issues: list[str] | None = None
    blockers: list[AssessmentBlockerRead] = Field(default_factory=list)


# ─────────────── Workstation ───────────────
class WorkstationRead(ORMModel):
    id: int
    workstation_ext_id: str
    department: str | None = None
    user_fullname: str | None = None
    current_os: str | None = None
    cpu_cores: int
    ram_gb: int
    disk_gb: int
    installed_software: list[str] | None = None
    assessment: AssessmentRead | None = None


# ─────────────── AuditSession ───────────────
class AuditSessionSummary(BaseModel):
    total: int
    ready: int
    upgrade_required: int
    blocked: int
    waves: dict[str, int]


class AuditSessionListItem(ORMModel):
    id: int
    filename: str
    target_os_id: int
    created_at: datetime
    summary: AuditSessionSummary | None = None
    rules_version: int = 1
    source_audit_id: int | None = None
    is_shared: bool = False


class AuditSessionRead(AuditSessionListItem):
    target_os_name: str
    workstations: list[WorkstationRead] = Field(default_factory=list)


class WorkstationUploadResult(BaseModel):
    workstation_id: str
    department: str
    user_fullname: str | None = None
    status: Status
    wave: int = Field(ge=1, le=3)
    score: float
    hardware_issues: list[str]
    installed_software: list[str]
    blocking_software: list[str]


class AuditUploadResponse(BaseModel):
    workstations: list[WorkstationUploadResult] = Field(default_factory=list)
    id: int
    session_id: int | None = None
    filename: str
    target_os: str
    created_at: datetime
    summary: AuditSessionSummary
    rules_version: int


class AuditRecheckRequest(BaseModel):
    target_os: str | None = Field(default=None, min_length=1, max_length=255)


class AuditAccessEventRead(BaseModel):
    actor_id: int
    recipient_id: int
    action: Literal["granted", "revoked"]
    occurred_at: datetime


class AuditGrantCreate(BaseModel):
    email: EmailStr = Field(max_length=255)


class AuditGrantRead(BaseModel):
    user_id: int
    email: EmailStr
    full_name: str
    is_active: bool
    granted_at: datetime
