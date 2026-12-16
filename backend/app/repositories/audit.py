"""Batch persistence and explicitly loaded audit projections."""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import asdict, dataclass
from types import TracebackType

from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, joinedload, selectinload, raiseload

from ..domain.audit import (
    CURRENT_RULES_VERSION,
    CatalogRule,
    Evaluation,
    GroupPolicy,
    LocalRule,
    TargetOS,
    Weights,
)
from ..domain.errors import AuditError
from ..core.config import settings as app_settings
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
    User,
    Workstation,
    workstation_software,
)
from ..schemas.audit import AuditAccessEventRead, AuditGrantRead, AuditSessionListItem, AuditSessionRead, AuditSessionSummary
from ..schemas.group_policy import CustomRuleCreate, PolicySettings
from ..services.group_policy import policy_scope
from ..domain.policy_defaults import DEFAULT_RULES
from ..models.audit import AuditAccessEvent, AuditReadGrant, PreparationPlan, ScenarioShelf

BATCH_SIZE = 500


def audit_readable_by(user_id: int):
    invitation = select(AuditReadGrant.audit_id).where(
        AuditReadGrant.user_id == user_id, AuditReadGrant.audit_id == AuditSession.id,
    ).exists()
    return or_(AuditSession.created_by == user_id, invitation)


@dataclass(frozen=True)
class AuditContext:
    target: TargetOS
    group_targets: dict[str, TargetOS]
    catalogs: dict[int, dict[str, CatalogRule]]
    software_ids: dict[str, int]
    policies: dict[str, GroupPolicy]


class AuditRepository:
    def __init__(self, db: Session):
        self.db = db

    def plan(self, audit_id: int, user_id: int, admin: bool) -> tuple[PreparationPlan | None, bool]:
        statement = select(AuditSession.created_by, PreparationPlan).outerjoin(
            PreparationPlan, PreparationPlan.audit_id == AuditSession.id
        ).where(AuditSession.id == audit_id)
        if not admin:
            statement = statement.where(audit_readable_by(user_id))
        row = self.db.execute(statement).one_or_none()
        if row is None:
            raise AuditError("audit_not_found", "Проверка недоступна", 404)
        return row[1], row[0] == user_id or admin

    def scenarios(self, audit_id: int, owner: int, entry: dict | None = None) -> list[dict]:
        self.managed(audit_id, owner, lock=entry is not None)
        shelf = self.db.get(ScenarioShelf, audit_id)
        entries = shelf.entries if shelf else []
        if entry is not None:
            entries = [entry, *(e for e in entries if e["options"] != entry["options"])][:5]
            if shelf is None:
                self.db.add(ScenarioShelf(audit_id=audit_id, entries=entries))
            else:
                shelf.entries = entries
        return entries

    def save_plan(self, audit_id: int, owner: int | None, tasks: dict, revision: int) -> None:
        self.managed(audit_id, owner, lock=True)
        current = self.db.get(PreparationPlan, audit_id)
        if (current.revision if current else 0) != revision:
            raise AuditError("plan_conflict", "План уже изменён. Загрузите последнюю версию.", 409)
        if current is None:
            self.db.add(PreparationPlan(audit_id=audit_id, revision=1, tasks=tasks))
        else:
            current.tasks = tasks
            current.revision += 1

    def managed(self, audit_id: int, owner_id: int | None, *, lock: bool = False) -> AuditSession:
        statement = select(AuditSession).where(AuditSession.id == audit_id)
        if owner_id is not None:
            statement = statement.where(AuditSession.created_by == owner_id)
        audit = self.db.scalar(statement.with_for_update() if lock else statement)
        if not audit:
            raise AuditError("audit_not_found", "Проверка недоступна для управления доступом", 404)
        return audit

    def active_recipient(self, email: str) -> User:
        recipients = list(self.db.scalars(select(User).where(
            func.lower(User.email) == email.lower(), User.is_active.is_(True),
        ).limit(2).with_for_update()))
        if len(recipients) != 1:
            raise AuditError("recipient_not_found", "Активная учётная запись с такой почтой не найдена", 404)
        return recipients[0]

    def grants(self, audit_id: int) -> list[AuditGrantRead]:
        rows = self.db.execute(select(
            User.id.label("user_id"), User.email, User.full_name, User.is_active, AuditReadGrant.granted_at,
        ).join(User, User.id == AuditReadGrant.user_id).where(AuditReadGrant.audit_id == audit_id)
            .order_by(AuditReadGrant.granted_at, User.id)).mappings()
        return [AuditGrantRead.model_validate(row) for row in rows]

    def access_events(self, audit_id: int) -> list[AuditAccessEventRead]:
        rows = self.db.execute(select(
            AuditAccessEvent.actor_id, AuditAccessEvent.recipient_id, AuditAccessEvent.action, AuditAccessEvent.occurred_at,
        ).where(AuditAccessEvent.audit_id == audit_id).order_by(AuditAccessEvent.id.desc()).limit(100)).mappings()
        return [AuditAccessEventRead.model_validate(row) for row in rows]

    def grant(self, audit_id: int, recipient: User, granted_by: int) -> AuditGrantRead:
        inserted = self.db.scalar(pg_insert(AuditReadGrant).values(
            audit_id=audit_id, user_id=recipient.id, granted_by=granted_by,
        ).on_conflict_do_nothing(index_elements=[AuditReadGrant.audit_id, AuditReadGrant.user_id])
            .returning(AuditReadGrant.user_id))
        if inserted is not None:
            self.db.add(AuditAccessEvent(audit_id=audit_id, actor_id=granted_by,
                                         recipient_id=recipient.id, action="granted"))
        row = self.db.get(AuditReadGrant, (audit_id, recipient.id))
        return AuditGrantRead(user_id=recipient.id, email=recipient.email, full_name=recipient.full_name,
                              is_active=recipient.is_active, granted_at=row.granted_at)

    def revoke(self, audit_id: int, user_id: int, actor_id: int) -> None:
        removed = self.db.scalar(delete(AuditReadGrant).where(
            AuditReadGrant.audit_id == audit_id, AuditReadGrant.user_id == user_id,
        ).returning(AuditReadGrant.user_id))
        if removed is not None:
            self.db.add(AuditAccessEvent(audit_id=audit_id, actor_id=actor_id,
                                         recipient_id=user_id, action="revoked"))

    def load_context(self, target_name: str, groups: set[str], owner_id: int | None = None) -> AuditContext:
        targets = {
            os.name: TargetOS(os.id, os.name, os.min_ram_gb, os.min_cpu_cores, os.min_disk_gb)
            for os in self.db.scalars(select(OperatingSystem))
        }
        target = targets.get(target_name)
        if target is None:
            raise AuditError(
                "target_os_not_found", f"Целевая ОС '{target_name}' не найдена."
            )
        software_ids = {
            name.lower(): id_
            for id_, name in self.db.execute(select(Software.id, Software.name))
        }
        # Preserve v1 creation of default policies, but do it in bounded batches.
        names = sorted(groups)
        scope = policy_scope(owner_id)
        registered = set(self.db.scalars(select(PolicyRow.group_name).where(PolicyRow.workspace_owner_id == scope)))
        if app_settings.deployment_mode == "production" and (unknown := groups - registered):
            examples = ", ".join(sorted(unknown)[:5])
            raise AuditError("unregistered_inventory_groups",
                f"Подразделения без политики ({len(unknown)}): {examples}. Сверьте названия с реестром "
                "или настройте группы в разделе «Критерии групп» перед загрузкой.", 422)
        by_name: dict[str, set[str]] = {}
        for group in registered | groups:
            by_name.setdefault(" ".join(group.split()).casefold(), set()).add(group)
        similar = [group for group in names if group not in registered
                   and len(by_name[" ".join(group.split()).casefold()]) > 1]
        if similar:
            examples = ", ".join(similar[:5])
            raise AuditError("ambiguous_inventory_groups",
                f"Похожие названия подразделений: {examples}. Используйте точные названия из «Критериев групп».", 422)
        defaults = PolicySettings().model_dump()
        for start in range(0, len(names), BATCH_SIZE):
            self.db.execute(
                pg_insert(PolicyRow)
                .values(
                    [
                        {
                            "group_name": name,
                            "workspace_owner_id": scope,
                            "settings": defaults,
                            "rules": deepcopy(DEFAULT_RULES),
                        }
                        for name in names[start : start + BATCH_SIZE]
                    ]
                )
                .on_conflict_do_nothing(index_elements=[PolicyRow.workspace_owner_id, PolicyRow.group_name])
            )
        policies: dict[str, GroupPolicy] = {}
        group_targets: dict[str, TargetOS] = {}
        for start in range(0, len(names), BATCH_SIZE):
            rows = self.db.scalars(
                select(PolicyRow)
                .where(PolicyRow.workspace_owner_id == scope, PolicyRow.group_name.in_(names[start : start + BATCH_SIZE]))
                .execution_options(populate_existing=True)
            )
            for row in rows:
                settings = PolicySettings.model_validate(row.settings)
                group_target = targets.get(settings.target_os) if settings.target_os else target
                if group_target is None:
                    raise AuditError("target_os_not_found", f"Целевая ОС группы «{row.group_name}» отсутствует в справочнике.", 422)
                group_targets[row.group_name] = group_target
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
        catalogs = {os.id: {} for os in {target, *group_targets.values()}}
        for rule, name in self.db.execute(
            select(CompatibilityRule, Software.name)
            .join(Software, CompatibilityRule.software_id == Software.id)
            .where(CompatibilityRule.target_os_id.in_(catalogs))
        ):
            catalogs[rule.target_os_id][name.lower()] = CatalogRule(
                rule.is_blocker, rule.analog_name, rule.comment, rule.status.value,
            )
        return AuditContext(target, group_targets, catalogs, software_ids, policies)

    def save(
        self,
        filename: str,
        creator_id: int | None,
        context: AuditContext,
        results: Sequence[Evaluation],
        summary: AuditSessionSummary,
        source_audit_id: int | None = None,
    ) -> AuditSession:
        installed_by_os: dict[int, set[str]] = {}
        for result in results:
            target_id = context.group_targets[result.item.department].id
            installed_by_os.setdefault(target_id, set()).update(name.lower() for name in result.item.installed_software)
        used_catalogs = {
            str(target_id): {name: asdict(rule) for name, rule in catalog.items() if name in installed_by_os.get(target_id, ())}
            for target_id, catalog in context.catalogs.items()
        }
        audit = AuditSession(
            filename=filename,
            target_os_id=context.target.id,
            created_by=creator_id,
            summary=summary.model_dump(),
            rules_version=CURRENT_RULES_VERSION,
            source_audit_id=source_audit_id,
            rule_basis={
                "target": asdict(context.target),
                "policies": {name: asdict(policy) for name, policy in context.policies.items()},
                "catalog": used_catalogs[str(context.target.id)],
                "group_targets": {name: asdict(target) for name, target in context.group_targets.items()},
                "catalogs_by_os": used_catalogs,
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
                    "target_os_id": context.group_targets[r.item.department].id,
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

    def station_history(self, audit_id: int, owner_id: int, station: str) -> list[dict]:
        # Only own, connected predecessors. An identically named PC in another upload is unrelated.
        chain = select(AuditSession.id, AuditSession.source_audit_id).where(
            AuditSession.id == audit_id, AuditSession.created_by == owner_id).cte("lineage", recursive=True)
        chain = chain.union(select(AuditSession.id, AuditSession.source_audit_id).join(
            chain, AuditSession.id == chain.c.source_audit_id).where(AuditSession.created_by == owner_id))
        statement = (select(AuditSession.id, AuditSession.created_at, Assessment.wave,
                            Workstation.ram_gb, Workstation.cpu_cores, Workstation.disk_gb, Workstation.department)
                     .join(chain, AuditSession.id == chain.c.id)
                     .join(Workstation, Workstation.audit_session_id == AuditSession.id)
                     .outerjoin(Assessment, Assessment.workstation_id == Workstation.id)
                     .where(Workstation.workstation_ext_id == station)
                     .order_by(AuditSession.created_at.desc(), AuditSession.id.desc()).limit(50))
        return [dict(row) for row in self.db.execute(statement).mappings()]

    def history(self, owner_id: int | None = None, *, include_shared: bool = False) -> list[AuditSessionListItem]:
        statement = select(AuditSession)
        if owner_id is not None:
            statement = statement.where(audit_readable_by(owner_id) if include_shared else AuditSession.created_by == owner_id)
        rows = self.db.scalars(
            statement.order_by(
                AuditSession.created_at.desc(), AuditSession.id.desc()
            )
        )
        return [AuditSessionListItem.model_validate(row).model_copy(update={
            "is_shared": owner_id is not None and row.created_by != owner_id,
        }) for row in rows]

    def read(self, session_id: int | None = None, *, owner_id: int | None = None,
             include_shared: bool = False) -> AuditSessionRead | None:
        statement = select(AuditSession).options(
            joinedload(AuditSession.target_os),
            selectinload(AuditSession.workstations)
            .selectinload(Workstation.assessment)
            .selectinload(Assessment.blockers),
            selectinload(AuditSession.workstations).selectinload(Workstation.assessment).joinedload(Assessment.target_os),
            raiseload("*"),
        )
        if owner_id is not None:
            statement = statement.where(audit_readable_by(owner_id) if include_shared else AuditSession.created_by == owner_id)
        if session_id is None:
            statement = statement.order_by(
                AuditSession.created_at.desc(), AuditSession.id.desc()
            ).limit(1)
        else:
            statement = statement.where(AuditSession.id == session_id)
        row = self.db.scalar(statement)
        return AuditSessionRead.model_validate(row).model_copy(update={
            "is_shared": owner_id is not None and row.created_by != owner_id,
        }) if row else None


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
