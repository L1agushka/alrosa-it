"""Batch persistence and explicitly loaded audit projections."""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass
from types import TracebackType

from sqlalchemy import insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload, selectinload, raiseload

from ..domain.audit import (
    CatalogRule,
    Evaluation,
    GroupPolicy,
    LocalRule,
    TargetOS,
    Weights,
)
from ..domain.errors import AuditError
from ..models import (
    Assessment,
    AssessmentBlocker,
    AssessmentStatus,
    AuditSession,
    BlockerSeverity,
    CompatibilityRule,
    GroupPolicy as PolicyRow,
    OperatingSystem,
    Software,
    Workstation,
    workstation_software,
)
from ..schemas.audit import AuditSessionListItem, AuditSessionRead, AuditSessionSummary
from ..schemas.group_policy import CustomRuleCreate, PolicySettings
from ..domain.policy_defaults import DEFAULT_RULES

BATCH_SIZE = 500


@dataclass(frozen=True)
class AuditContext:
    target: TargetOS
    catalog: dict[str, CatalogRule]
    software_ids: dict[str, int]
    policies: dict[str, GroupPolicy]


class AuditRepository:
    def __init__(self, db: Session):
        self.db = db

    def load_context(self, target_name: str, groups: set[str]) -> AuditContext:
        target = self.db.scalar(
            select(OperatingSystem).where(OperatingSystem.name == target_name)
        )
        if target is None:
            raise AuditError(
                "target_os_not_found", f"Целевая ОС '{target_name}' не найдена."
            )
        catalog = {
            name.lower(): CatalogRule(rule.is_blocker, rule.analog_name, rule.comment, rule.status.value)
            for rule, name in self.db.execute(
                select(CompatibilityRule, Software.name)
                .join(Software, CompatibilityRule.software_id == Software.id)
                .where(CompatibilityRule.target_os_id == target.id)
            )
        }
        software_ids = {
            name.lower(): id_
            for id_, name in self.db.execute(select(Software.id, Software.name))
        }
        # Preserve v1 creation of default policies, but do it in bounded batches.
        names = sorted(groups)
        defaults = PolicySettings().model_dump()
        for start in range(0, len(names), BATCH_SIZE):
            self.db.execute(
                pg_insert(PolicyRow)
                .values(
                    [
                        {
                            "group_name": name,
                            "settings": defaults,
                            "rules": deepcopy(DEFAULT_RULES),
                        }
                        for name in names[start : start + BATCH_SIZE]
                    ]
                )
                .on_conflict_do_nothing(index_elements=[PolicyRow.group_name])
            )
        policies: dict[str, GroupPolicy] = {}
        for start in range(0, len(names), BATCH_SIZE):
            rows = self.db.scalars(
                select(PolicyRow)
                .where(PolicyRow.group_name.in_(names[start : start + BATCH_SIZE]))
                .execution_options(populate_existing=True)
            )
            for row in rows:
                settings = PolicySettings.model_validate(row.settings)
                rules = [
                    CustomRuleCreate.model_validate(
                        {k: v for k, v in rule.items() if k != "id"}
                    )
                    for rule in row.rules
                ]
                policies[row.group_name] = GroupPolicy(
                    settings.minRam,
                    settings.minCores,
                    settings.minDisk,
                    settings.maxGap,
                    Weights(**settings.weights),
                    tuple(
                        LocalRule(r.pattern, r.status, r.alternative, r.note, r.weight)
                        for r in rules
                    ),
                )
        return AuditContext(
            TargetOS(
                target.id,
                target.name,
                target.min_ram_gb,
                target.min_cpu_cores,
                target.min_disk_gb,
            ),
            catalog,
            software_ids,
            policies,
        )

    def save(
        self,
        filename: str,
        creator_id: int | None,
        context: AuditContext,
        results: Sequence[Evaluation],
        summary: AuditSessionSummary,
        source_audit_id: int | None = None,
    ) -> AuditSession:
        installed = {name.lower() for result in results for name in result.item.installed_software}
        audit = AuditSession(
            filename=filename,
            target_os_id=context.target.id,
            created_by=creator_id,
            summary=summary.model_dump(),
            rules_version=2,
            source_audit_id=source_audit_id,
            rule_basis={
                "target": asdict(context.target),
                "policies": {name: asdict(policy) for name, policy in context.policies.items()},
                "catalog": {name: asdict(rule) for name, rule in context.catalog.items() if name in installed},
            },
        )
        self.db.add(audit)
        self.db.flush()
        for start in range(0, len(results), BATCH_SIZE):
            batch = results[start : start + BATCH_SIZE]
            rows = [
                {
                    "audit_session_id": audit.id,
                    "workstation_ext_id": r.item.workstation_id,
                    "department": r.item.department,
                    "user_fullname": r.item.user_fullname,
                    "current_os": r.item.current_os,
                    "ram_gb": r.item.ram_gb,
                    "cpu_cores": r.item.cpu_cores,
                    "disk_gb": r.item.disk_gb,
                    "installed_software": list(r.item.installed_software),
                }
                for r in batch
            ]
            # Correlate by stable keys; RETURNING order is deliberately irrelevant.
            ids = {
                ext: id_
                for id_, ext in self.db.execute(
                    insert(Workstation).returning(
                        Workstation.id, Workstation.workstation_ext_id
                    ),
                    rows,
                )
            }
            assessments = [
                {
                    "workstation_id": ids[r.item.workstation_id],
                    "target_os_id": context.target.id,
                    "status": AssessmentStatus(r.status),
                    "wave": r.wave,
                    "score": r.score,
                    "hardware_issues": list(r.hardware_issues) or None,
                }
                for r in batch
            ]
            assessment_ids = {
                ws: id_
                for id_, ws in self.db.execute(
                    insert(Assessment).returning(
                        Assessment.id, Assessment.workstation_id
                    ),
                    assessments,
                )
            }
            links, blockers = [], []
            for result in batch:
                ws_id = ids[result.item.workstation_id]
                known_ids = {
                    context.software_ids[name.lower()]
                    for name in result.item.installed_software
                    if name.lower() in context.software_ids
                }
                links.extend(
                    {"workstation_id": ws_id, "software_id": sw}
                    for sw in sorted(known_ids)
                )
                for issue in result.software_issues:
                    blockers.append(
                        {
                            "assessment_id": assessment_ids[ws_id],
                            "software_id": context.software_ids.get(issue.name.lower()),
                            "severity": BlockerSeverity.software,
                            "message": issue.description(),
                        }
                    )
            for table, values in (
                (workstation_software, links),
                (AssessmentBlocker, blockers),
            ):
                for offset in range(0, len(values), BATCH_SIZE):
                    self.db.execute(insert(table), values[offset : offset + BATCH_SIZE])
        return audit

    def history(self, owner_id: int | None = None) -> list[AuditSessionListItem]:
        statement = select(AuditSession)
        if owner_id is not None:
            statement = statement.where(AuditSession.created_by == owner_id)
        rows = self.db.scalars(
            statement.order_by(
                AuditSession.created_at.desc(), AuditSession.id.desc()
            )
        )
        return [AuditSessionListItem.model_validate(row) for row in rows]

    def read(self, session_id: int | None = None, *, owner_id: int | None = None) -> AuditSessionRead | None:
        statement = select(AuditSession).options(
            joinedload(AuditSession.target_os),
            selectinload(AuditSession.workstations)
            .selectinload(Workstation.assessment)
            .selectinload(Assessment.blockers),
            raiseload("*"),
        )
        if owner_id is not None:
            statement = statement.where(AuditSession.created_by == owner_id)
        if session_id is None:
            statement = statement.order_by(
                AuditSession.created_at.desc(), AuditSession.id.desc()
            ).limit(1)
        else:
            statement = statement.where(AuditSession.id == session_id)
        row = self.db.scalar(statement)
        return AuditSessionRead.model_validate(row) if row else None


class AuditUnitOfWork:
    """Owns the request-scoped session transaction, including SQLAlchemy autobegin.

    Never use with a session containing another use case's pending writes.
    Parsing happens before entry; repositories never commit independently.
    """

    def __init__(self, db: Session):
        self.db = db
        self.audits = AuditRepository(db)

    def __enter__(self) -> "AuditUnitOfWork":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if exc_type is not None:
            self.db.rollback()
            return
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
