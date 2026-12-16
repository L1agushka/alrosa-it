"""Private chat persistence. Locks reserve budget before external I/O."""
from __future__ import annotations
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from sqlalchemy import JSON, case, cast, exists, select, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload
from ..core.config import settings
from ..domain.errors import AuditError
from ..models import AuditSession, Workstation, Assessment, AssessmentBlocker, OperatingSystem, User
from ..models.enums import AssessmentStatus
from ..models.assistant import Conversation, AssistantTurn, AssistantBudget, ConditionRevision, AssistantMaterial
from ..schemas.migration_conditions import Conditions, ConditionsRevision
from ..schemas.assistant import ConversationRead, TurnRead
from ..domain.audit import InventoryItem


PRIVACY_LOCK_NAMESPACE = 43108


class AssistantRepository:
    def __init__(self, db: Session):
        self.db = db

    def model_free(self, owner_id: int) -> bool:
        return self.db.scalar(select(User.llm_privacy_mode).where(User.id == owner_id, User.is_active.is_(True))) is not False

    def lock_model_dispatch(self, owner_id: int) -> None:
        self.db.execute(select(func.pg_advisory_xact_lock_shared(PRIVACY_LOCK_NAMESPACE, owner_id)))

    def registry_access(self, owner_id: int) -> bool:
        query = select(User.llm_registry_access).where(
            User.id == owner_id, User.is_active.is_(True), User.llm_privacy_mode.is_(False),
        )
        return self.db.scalar(query) is True

    def _lock_account(self, owner_id: int) -> User:
        self.db.execute(select(func.pg_advisory_xact_lock(PRIVACY_LOCK_NAMESPACE, owner_id)))
        user = self.db.scalar(select(User).where(
            User.id == owner_id, User.is_active.is_(True),
        ).with_for_update().execution_options(populate_existing=True))
        if user is None:
            raise AuditError("account_unavailable", "Учётная запись недоступна", 403)
        return user

    def set_model_free(self, owner_id: int, enabled: bool) -> bool:
        user = self._lock_account(owner_id)
        user.llm_privacy_mode = enabled
        if enabled:
            user.llm_registry_access = False
        return enabled

    def set_registry_access(self, owner_id: int, enabled: bool) -> bool:
        user = self._lock_account(owner_id)
        if enabled and user.llm_privacy_mode:
            raise AuditError("privacy_mode_enabled", "Сначала отключите режим конфиденциальности", 409)
        user.llm_registry_access = enabled
        return enabled

    def owned(self, id_: str, owner_id: int, *, lock: bool = False) -> Conversation:
        query = select(Conversation).where(Conversation.id == id_, Conversation.owner_id == owner_id)
        row = self.db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
        if row is None:
            raise AuditError("conversation_not_found", "Диалог не найден", 404)
        return row

    def condition_versions(self, id_: str, limit: int = 25) -> list[ConditionsRevision]:
        query = select(ConditionRevision).where(ConditionRevision.conversation_id == id_)
        return [ConditionsRevision.model_validate(row) for row in self.db.scalars(
            query.order_by(ConditionRevision.revision.desc()).limit(limit)
        )]

    def latest_audit_conditions(self, id_: str, audit_id: int) -> ConditionsRevision | None:
        row = self.db.scalar(select(ConditionRevision).where(
            ConditionRevision.conversation_id == id_, ConditionRevision.audit_id == audit_id,
        ).order_by(ConditionRevision.revision.desc()).limit(1))
        return ConditionsRevision.model_validate(row) if row else None

    def materials(self, id_: str) -> list[AssistantMaterial]:
        return list(self.db.scalars(select(AssistantMaterial).where(AssistantMaterial.conversation_id == id_)
                                    .order_by(AssistantMaterial.created_at.desc(), AssistantMaterial.id)))

    def insert_material(self, id_: str, name: str, digest: str, content: str) -> AssistantMaterial:
        row = AssistantMaterial(id=str(uuid4()), conversation_id=id_, name=name, digest=digest, text=content)
        self.db.add(row)
        self.db.flush()
        return row

    def save_conditions(self, chat: Conversation, revision: int, conditions: Conditions) -> ConditionsRevision:
        row = ConditionRevision(conversation_id=chat.id, revision=revision, audit_id=chat.audit_session_id,
                                conditions=conditions.model_dump(mode="json"))
        self.db.add(row)
        self.db.flush()
        return ConditionsRevision.model_validate(row)

    def list(self, owner_id: int) -> list[ConversationRead]:
        return [ConversationRead.model_validate(row) for row in self.db.scalars(
            select(Conversation).where(Conversation.owner_id == owner_id)
            .order_by(Conversation.created_at.desc()).limit(50))]

    def audit_context(self, audit_id: int | None, owner_id: int, admin: bool) -> dict:
        if audit_id is None:
            return {"audit": None, "notice": "Реестр не подключён. Нельзя сообщать результаты его проверки."}
        audit = self.accessible_audit(audit_id, owner_id, admin)
        if audit is None:
            raise AuditError("audit_not_found", "Аудит недоступен для подключения", 404)
        return self._audit_context(audit)

    def accessible_audit(self, audit_id: int, owner_id: int, admin: bool) -> AuditSession | None:
        query = select(AuditSession).where(AuditSession.id == audit_id)
        if not admin:
            query = query.where(AuditSession.created_by == owner_id)
        return self.db.scalar(query)

    def _audit_context(self, audit: AuditSession) -> dict:
        audit_id = audit.id
        groups = self.db.execute(select(Workstation.department, func.count(Workstation.id))
            .where(Workstation.audit_session_id == audit_id).group_by(Workstation.department)
            .order_by(func.count(Workstation.id).desc()).limit(20)).all()
        issues = self.db.execute(select(AssessmentBlocker.message, func.count(AssessmentBlocker.id))
            .join(Assessment, Assessment.id == AssessmentBlocker.assessment_id)
            .join(Workstation, Workstation.id == Assessment.workstation_id)
            .where(Workstation.audit_session_id == audit_id).group_by(AssessmentBlocker.message)
            .order_by(func.count(AssessmentBlocker.id).desc()).limit(15)).all()
        distribution = self.db.execute(select(Workstation.department, Assessment.status, Assessment.wave, func.count(Workstation.id))
            .outerjoin(Assessment, Assessment.workstation_id == Workstation.id)
            .where(Workstation.audit_session_id == audit_id)
            .group_by(Workstation.department, Assessment.status, Assessment.wave)
            .order_by(Workstation.department, Assessment.status, Assessment.wave)).all()
        status_counts: dict[tuple[str, str], int] = {}
        wave_counts = dict.fromkeys(("wave_1", "wave_2", "wave_3", "unassigned"), 0)
        department_waves: dict[str, dict[str, int]] = {}
        for name, status, wave, count in distribution:
            department = name or "Без подразделения"
            status_key = (department, status.value if status else "unassessed")
            status_counts[status_key] = status_counts.get(status_key, 0) + count
            wave_key = f"wave_{wave}" if wave in (1, 2, 3) else "unassigned"
            wave_counts[wave_key] += count
            counts = department_waves.setdefault(department, dict.fromkeys(wave_counts, 0))
            counts[wave_key] += count
        target_breakdown = self.db.execute(
            select(OperatingSystem.name, func.count(Assessment.id))
            .select_from(Workstation)
            .join(Assessment, Assessment.workstation_id == Workstation.id)
            .join(OperatingSystem, OperatingSystem.id == Assessment.target_os_id)
            .where(Workstation.audit_session_id == audit_id)
            .group_by(OperatingSystem.name)
            .order_by(func.count(Assessment.id).desc(), OperatingSystem.name)
        ).all()
        obstacles = self.db.execute(select(AssessmentBlocker.message,
                func.count(func.distinct(Workstation.id)))
            .join(Assessment, Assessment.id == AssessmentBlocker.assessment_id)
            .join(Workstation, Workstation.id == Assessment.workstation_id)
            .where(Workstation.audit_session_id == audit_id).group_by(AssessmentBlocker.message)
            .order_by(func.count(func.distinct(Workstation.id)).desc(), AssessmentBlocker.message).limit(5)).all()
        return {"audit_id": audit.id, "filename": audit.filename, "summary": audit.summary, "rules_version": audit.rules_version,
                "target_os": audit.target_os_name,
                "target_os_breakdown": [{"name": name, "count": count} for name, count in target_breakdown],
                "groups": [{"name": name, "count": count} for name, count in groups],
                "software_issues": [{"reason": message, "occurrences": count} for message, count in issues],
                "distribution": [{"department": department, "status": status, "count": count}
                                 for (department, status), count in status_counts.items()],
                "wave_counts": wave_counts,
                "department_wave_counts": [{"department": name, **counts}
                                           for name, counts in department_waves.items()],
                "saved_blocker_rules": [{"department": name, "pattern": rule["pattern"], "reason": rule["note"]}
                    for name, policy in (audit.rule_basis or {}).get("policies", {}).items()
                    for rule in policy.get("rules", []) if rule.get("status") == "blocker"],
                "obstacles": [{"reason": message, "workstations": count} for message, count in obstacles],
                "notice": "Сохранённая проверка. Рабочие сценарии и полноту совместимости нужно подтвердить."}

    def decision_places(self, audit_id: int, source_id: int | None, workstation: str | None):
        load = selectinload(Workstation.assessment).options(
            selectinload(Assessment.blockers), selectinload(Assessment.target_os),
        )
        query = select(Workstation).where(Workstation.audit_session_id == audit_id).options(load)
        if workstation is not None:
            query = query.where(Workstation.workstation_ext_id == workstation)
        else:
            priority = case((Assessment.status == AssessmentStatus.blocked, 0),
                            (Assessment.status == AssessmentStatus.upgrade_required, 1),
                            (Assessment.status == AssessmentStatus.ready, 2), else_=3)
            query = query.outerjoin(Assessment).order_by(priority, Workstation.workstation_ext_id).limit(25)
        rows = self.db.scalars(query).all()
        previous = {}
        if source_id is not None and rows:
            previous = {row.workstation_ext_id: row for row in self.db.scalars(select(Workstation).where(
                Workstation.audit_session_id == source_id,
                Workstation.workstation_ext_id.in_([row.workstation_ext_id for row in rows]),
            ).options(load))}
        return rows, previous

    def map_evidence(self, audit_id: int, status: str, department: str | None, reason: str | None) -> dict:
        scope = [Workstation.audit_session_id == audit_id, Assessment.status == AssessmentStatus(status)]
        departments = self.db.execute(select(Workstation.department, func.count(Workstation.id))
            .join(Assessment, Assessment.workstation_id == Workstation.id)
            .where(*scope).group_by(Workstation.department).order_by(Workstation.department)).all()
        if department:
            scope.append(Workstation.department == department)
        reasons = self.db.execute(select(AssessmentBlocker.message, func.count(func.distinct(Workstation.id)))
            .join(Assessment, Assessment.id == AssessmentBlocker.assessment_id)
            .join(Workstation, Workstation.id == Assessment.workstation_id).where(*scope)
            .group_by(AssessmentBlocker.message)
            .order_by(func.count(func.distinct(Workstation.id)).desc(), AssessmentBlocker.message).limit(6)).all()
        if reason:
            scope.append(Assessment.blockers.any(AssessmentBlocker.message == reason))
        count = self.db.scalar(select(func.count(Workstation.id)).join(Assessment).where(*scope))
        rows = self.db.scalars(select(Workstation).join(Assessment).where(*scope)
            .options(selectinload(Workstation.assessment).selectinload(Assessment.blockers))
            .order_by(Workstation.workstation_ext_id, Workstation.id).limit(25)).all()
        audit = self.db.get(AuditSession, audit_id)
        return {"count": count, "source_audit_id": audit.source_audit_id, "department": department or "", "reason": reason or "",
                "departments": [{"name": name, "count": total} for name, total in departments if name],
                "reasons": [{"message": message, "count": total} for message, total in reasons],
                "workstations": [{"id": row.workstation_ext_id, "department": row.department,
                    "hardware": row.assessment.hardware_issues or [],
                    "software": [blocker.message for blocker in row.assessment.blockers]} for row in rows]}

    def create(self, owner_id: int, title: str, audit_id: int | None) -> ConversationRead:
        row = Conversation(id=str(uuid4()), owner_id=owner_id, title=title, audit_session_id=audit_id)
        self.db.add(row)
        self.db.flush()
        result = ConversationRead.model_validate(row)
        return result

    def turns(self, conversation_id: str) -> list[TurnRead]:
        return [TurnRead.model_validate(row) for row in self.db.scalars(select(AssistantTurn)
            .where(AssistantTurn.conversation_id == conversation_id)
            .order_by(AssistantTurn.created_at, AssistantTurn.id).limit(100))]

    def reserved_total(self) -> Decimal:
        budget = self.db.get(AssistantBudget, 1)
        return budget.allocated_usd if budget else Decimal(0)

    def lock_budget(self) -> AssistantBudget:
        self.db.execute(insert(AssistantBudget).values(id=1, allocated_usd=0).on_conflict_do_nothing())
        return self.db.scalar(select(AssistantBudget).where(AssistantBudget.id == 1).with_for_update())

    @staticmethod
    def allocate_budget(budget: AssistantBudget, cost: Decimal, limit: Decimal) -> None:
        if cost and budget.allocated_usd + cost > limit:
            raise AuditError("assistant_budget_exceeded", "Лимит расходов ассистента исчерпан. Ручной анализ доступен", 429)
        budget.allocated_usd += cost

    def reserve(self, conversation_id: str, owner_id: int, request_id: str, prompt: str,
                cost: Decimal, limit: Decimal, expected_base: int | None, *, registry_model: bool = False) -> tuple[TurnRead, bool]:
        budget = self.lock_budget()
        chat = self.owned(conversation_id, owner_id, lock=True)
        if chat.audit_session_id != expected_base:
            raise AuditError("audit_changed", "Реестр диалога изменился. Обновите диалог перед запросом", 409)
        existing = self.db.scalar(select(AssistantTurn).where(
            AssistantTurn.conversation_id == conversation_id, AssistantTurn.request_id == request_id))
        if existing:
            if existing.prompt != prompt or existing.registry_model != registry_model:
                raise AuditError("request_id_conflict", "Этот идентификатор уже использован для другого сообщения", 409)
            result = TurnRead.model_validate(existing)
            return result, False
        pending = self.db.scalar(select(AssistantTurn).where(
            AssistantTurn.conversation_id == conversation_id, AssistantTurn.status == "pending"))
        if pending:
            timeout = 240 if pending.registry_model else 120
            if pending.created_at > datetime.utcnow() - timedelta(seconds=timeout):
                raise AuditError("conversation_busy", "Ответ ещё формируется. Дождитесь завершения", 409)
            pending.status, pending.error_code = "failed", "request_interrupted"
        showcase_turn_limit = settings.showcase_registry_turn_limit
        if registry_model and settings.deployment_mode == "showcase" and showcase_turn_limit > 0:
            turns = self.db.scalar(select(func.count()).select_from(AssistantTurn)
                .join(Conversation).where(Conversation.owner_id == owner_id, AssistantTurn.registry_model.is_(True)))
            if turns >= showcase_turn_limit:
                raise AuditError("showcase_model_limit", "Лимит запросов модели для этой демосессии исчерпан", 429)
        self.allocate_budget(budget, cost, limit)
        row = AssistantTurn(id=str(uuid4()), conversation_id=conversation_id,
            request_id=request_id, status="pending", prompt=prompt, reserved_usd=cost,
            base_audit_id=expected_base, registry_model=registry_model)
        self.db.add(row)
        self.db.flush()
        result = TurnRead.model_validate(row)
        return result, True


    def stored_audit(self, audit_id: int) -> AuditSession:
        return self.db.get(AuditSession, audit_id)

    def inventory(self, audit_id: int) -> tuple[InventoryItem, ...]:
        return tuple(InventoryItem(row.workstation_ext_id, row.department or "Общий", row.ram_gb,
            row.cpu_cores, row.disk_gb, tuple(row.installed_software or []), row.user_fullname, row.current_os)
            for row in self.db.scalars(select(Workstation).where(Workstation.audit_session_id == audit_id)
                                      .order_by(Workstation.id)))

    def registry_page(self, audit_id: int, *, offset: int, limit: int, workstation_ids: list[str],
                      department: str | None, wave: int | None, software: str | None,
                      ram_below_gb: int | None) -> tuple[int, list[Workstation]]:
        filters = [Workstation.audit_session_id == audit_id]
        if workstation_ids:
            filters.append(Workstation.workstation_ext_id.in_(workstation_ids))
        if department is not None:
            filters.append(Workstation.department == department)
        if wave is not None:
            filters.append(Workstation.assessment.has(Assessment.wave == wave))
        if ram_below_gb is not None:
            filters.append(Workstation.ram_gb < ram_below_gb)
        if software is not None:
            raw = Workstation.installed_software
            array = case((func.json_typeof(raw) == "array", raw), else_=cast("[]", JSON))
            names = func.json_array_elements_text(array).column_valued("name")
            filters.append(exists(select(1).where(names.icontains(software, autoescape=True))))
        load = selectinload(Workstation.assessment).options(
            selectinload(Assessment.blockers), selectinload(Assessment.target_os),
        )
        count = self.db.scalar(select(func.count(Workstation.id)).where(*filters)) or 0
        query = select(Workstation).where(*filters).options(load).order_by(Workstation.id).offset(offset).limit(limit)
        return count, list(self.db.scalars(query))

    def turn(self, conversation_id: str, turn_id: str, *, lock: bool = True) -> AssistantTurn:
        query = select(AssistantTurn).where(AssistantTurn.conversation_id == conversation_id, AssistantTurn.id == turn_id)
        row = self.db.scalar(query.with_for_update() if lock else query)
        if row is None:
            raise AuditError("turn_not_found", "Ответ не найден", 404)
        return row

    def bind_applied(self, chat: Conversation, turn: AssistantTurn, audit_id: int) -> None:
        turn.applied_audit_id = audit_id
        chat.audit_session_id = audit_id

    def has_pending(self, conversation_id: str) -> bool:
        return self.db.scalar(select(AssistantTurn.id).where(
            AssistantTurn.conversation_id == conversation_id, AssistantTurn.status == "pending").limit(1)) is not None

    def finish(self, id_: str, response: dict | None, usage: dict | None,
               estimated: Decimal | None, error: str | None, sources: list[dict] | None = None,
               condition_suggestions: dict[str, str] | None = None) -> TurnRead:
        row = self.db.scalar(select(AssistantTurn).where(AssistantTurn.id == id_).with_for_update())
        row.response, row.usage, row.estimated_usd = response, usage, estimated
        row.material_sources = sources
        row.condition_suggestions = condition_suggestions
        row.status, row.error_code = ("failed", error) if error else ("succeeded", None)
        result = TurnRead.model_validate(row)
        return result


class AssistantUnitOfWork:
    def __init__(self, db: Session):
        self.db = db
        self.repository = AssistantRepository(db)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type is not None:
            self.db.rollback()
            return
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
