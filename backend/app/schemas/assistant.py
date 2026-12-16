"""Migration-specific replacement for Sinoniks Requirements19, not a prompt alias."""
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .audit import AuditSessionSummary

ConditionKey = Literal["target", "software", "workflows", "peripherals", "integrations"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Question(StrictModel):
    id: str = Field(min_length=1, max_length=48, pattern=r"^[a-z0-9_-]+$")
    text: str = Field(min_length=1, max_length=400)
    options: list[str] = Field(default_factory=list, max_length=6)
    condition: ConditionKey | None = None


class DiagramNode(StrictModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_-]+$")
    label: str = Field(min_length=1, max_length=160)
    stage: Literal["current", "checks", "preparation", "target"]
    state: Literal["known", "proposed", "unknown"]


class DiagramEdge(StrictModel):
    source: str
    target: str
    label: str = Field(default="", max_length=120)


class MigrationDiagram(StrictModel):
    layout: Literal["legacy", "migration_path"] = "legacy"
    title: str = Field(min_length=1, max_length=120)
    nodes: list[DiagramNode] = Field(min_length=1, max_length=12)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def valid_references(self):
        ids = {node.id for node in self.nodes}
        if len(ids) != len(self.nodes) or any(e.source not in ids or e.target not in ids for e in self.edges):
            raise ValueError("Diagram IDs must be unique and references must exist")
        if self.layout == "migration_path":
            stages = [node.stage for node in self.nodes]
            if len(self.nodes) != 4 or set(stages) != {"current", "checks", "preparation", "target"}:
                raise ValueError("Migration path needs exactly one node for each of its four stages")
            ordered = {node.stage:node.id for node in self.nodes}
            sequence = [ordered[stage] for stage in ("current", "checks", "preparation", "target")]
            allowed = set(zip(sequence, sequence[1:]))
            if any((edge.source, edge.target) not in allowed for edge in self.edges):
                raise ValueError("Migration path edges must follow the stage order")
        return self


class InventorySelector(StrictModel):
    department: str | None = Field(default=None, max_length=255)
    workstation_ids: list[str] = Field(default_factory=list, max_length=200)
    user_fullname: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def needs_scope(self):
        if not (self.department or self.workstation_ids or self.user_fullname):
            raise ValueError("Select a department, workstation IDs or an exact employee name")
        return self


class InventoryUpdates(StrictModel):
    department: str | None = Field(default=None, max_length=255)
    user_fullname: str | None = Field(default=None, max_length=255)
    current_os: str | None = Field(default=None, max_length=100)
    ram_gb: int | None = Field(default=None, ge=0, le=1048576, strict=True)
    cpu_cores: int | None = Field(default=None, ge=0, le=1048576, strict=True)
    disk_gb: int | None = Field(default=None, ge=0, le=1048576, strict=True)
    installed_software: list[str] | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def valid_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must change")
        for field in ("department", "ram_gb", "cpu_cores", "disk_gb", "installed_software"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        if self.department is not None and not self.department:
            raise ValueError("Department cannot be blank")
        if self.installed_software and any(not name.strip() or len(name) > 255 for name in self.installed_software):
            raise ValueError("Software names must contain 1–255 characters")
        return self


class InventoryChange(StrictModel):
    reason: str = Field(min_length=1, max_length=500)
    selector: InventorySelector
    updates: InventoryUpdates


class InventoryAddition(StrictModel):
    workstation_id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
    department: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f\x7f]+$")
    current_os: str = Field(min_length=1, max_length=100)
    ram_gb: int = Field(ge=0, le=1048576, strict=True)
    cpu_cores: int = Field(ge=1, le=1048576, strict=True)
    disk_gb: int = Field(ge=0, le=1048576, strict=True)
    installed_software: list[Annotated[str, Field(min_length=1, max_length=255, pattern=r"^[^;\x00-\x1f\x7f]+$")]] = Field(max_length=200)


class BlockerProposal(StrictModel):
    department: str = Field(min_length=1, max_length=255, pattern=r"^[^\x00-\x1f\x7f]+$")
    software_name: str = Field(min_length=2, max_length=120, pattern=r"^[^\x00-\x1f\x7f]+$")
    reason: str = Field(min_length=1, max_length=500)


class ProposedPlanStep(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    owner: str = Field(default="", max_length=100)
    criteria: str = Field(default="", max_length=280)


class ProposedCondition(StrictModel):
    field: ConditionKey
    detail: str = Field(min_length=1, max_length=400)


class PlanProposal(StrictModel):
    step: ProposedPlanStep | None = None
    condition: ProposedCondition | None = None

    @model_validator(mode="after")
    def needs_change(self):
        if not self.step and not self.condition:
            raise ValueError("Добавьте шаг или условие проверки")
        return self


class MigrationAnswer(StrictModel):
    message: str = Field(min_length=1, max_length=8000)
    questions: list[Question] = Field(default_factory=list, max_length=4)
    facts: list[str] = Field(default_factory=list, max_length=12)
    unknowns: list[str] = Field(default_factory=list, max_length=12)
    actions: list[str] = Field(default_factory=list, max_length=12)
    diagram: MigrationDiagram | None = None
    changes: list[InventoryChange] = Field(default_factory=list, max_length=5)
    additions: list[InventoryAddition] = Field(default_factory=list, max_length=5)
    blocker_proposal: BlockerProposal | None = None
    plan_proposal: PlanProposal | None = None

    @model_validator(mode="after")
    def separate_blocker(self):
        if self.blocker_proposal and (self.changes or self.additions):
            raise ValueError("Propose one software blocker separately from inventory edits")
        return self


class ConversationCreate(StrictModel):
    audit_session_id: int | None = Field(default=None, gt=0)
    title: str = Field(default="План перехода", min_length=1, max_length=120)


class DepartmentMove(StrictModel):
    destination: str = Field(min_length=1, max_length=255, pattern=r'^[^\x00-\x1f\x7f]+$')
    department: str | None = Field(default=None, min_length=1, max_length=255)
    workstation_id: str | None = Field(default=None, min_length=1, max_length=255)

    @model_validator(mode="after")
    def one_scope(self):
        if bool(self.department) == bool(self.workstation_id):
            raise ValueError("Выберите одно рабочее место или одно подразделение")
        return self


class ClarificationSubmission(StrictModel):
    turn_id: UUID
    answers: dict[str, str] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def bounded_answers(self):
        if any(not value.strip() or len(value) > 1500 for value in self.answers.values()):
            raise ValueError("Допустимо от 1 до 1500 символов на ответ")
        return self


class ContextOptions(StrictModel):
    history: bool = Field(True, strict=True)
    documents: bool = Field(True, strict=True)
    rows: bool = Field(True, strict=True)
    rules: bool = Field(True, strict=True)


class TurnCreate(StrictModel):
    context: ContextOptions = Field(default_factory=ContextOptions)
    material_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=5)
    request_id: UUID
    message: str = Field(min_length=1, max_length=6000)
    cloud_task: Literal["plan", "compatibility", "risks"] | None = None
    registry_model: bool = Field(default=False, strict=True)
    department_move: DepartmentMove | None = None
    clarification: ClarificationSubmission | None = None

    @model_validator(mode="after")
    def clarification_is_private(self):
        if self.material_ids and (not self.context.documents or self.cloud_task or self.department_move or self.clarification
                                  or len(set(self.material_ids)) != len(self.material_ids)):
            raise ValueError("Выберите разные документы для обычного сообщения")
        if self.registry_model and (self.cloud_task or self.department_move):
            raise ValueError("Подключение модели к реестру используется только в диалоге")
        if self.clarification and (self.cloud_task or self.department_move):
            raise ValueError("Уточнения отправляются отдельным действием")
        return self


class ConversationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    audit_session_id: int | None
    created_at: datetime


class MaterialRead(StrictModel):
    created_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    digest: str


class MaterialSource(StrictModel):
    id: str
    name: str
    digest: str
    line: int
    excerpt: str


class TurnRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    request_id: str
    status: str
    prompt: str
    response: MigrationAnswer | None
    error_code: str | None
    created_at: datetime
    base_audit_id: int | None = None
    registry_model: bool = False
    applied_audit_id: int | None = None
    material_sources: list[MaterialSource] | None = None
    condition_suggestions: dict[ConditionKey, str] | None = None


class ApplyChanges(StrictModel):
    expected_impact: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    expected_base_audit_id: int = Field(gt=0)
    employee_names: dict[str, Annotated[str, Field(max_length=255, pattern=r"^[^\x00-\x1f\x7f]*$")]] = Field(default_factory=dict, max_length=5)
    policy_revision: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class AuditTargetCount(StrictModel):
    name: str
    count: int = Field(gt=0)


class TurnAuditSource(StrictModel):
    audit_id: int
    target_os: str
    rules_version: int
    summary: AuditSessionSummary | None
    target_os_breakdown: list[AuditTargetCount] = Field(default_factory=list)
