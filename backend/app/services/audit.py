"""Audit use cases: orchestration and transaction boundary, without SQL or HTTP."""

from dataclasses import dataclass
from hashlib import sha256

from ..domain.audit import CURRENT_RULES_VERSION, Evaluation, InventoryItem, evaluate
from ..domain.errors import AuditError
from ..repositories.audit import AuditUnitOfWork
from ..schemas.audit import (
    AuditAccessEventRead,
    AuditGrantRead,
    AuditSessionListItem,
    AuditSessionRead,
    AuditSessionSummary,
    AuditUploadResponse,
    WorkstationUploadResult,
)
from ..schemas.audit_comparison import AuditComparison, ComparisonFilter
from ..schemas.assistant import InventoryChange, InventorySelector, InventoryUpdates
from .audit_comparison import compare_audits
from ..schemas.preparation import PlanUpdate, PlanView
from ..schemas.scenarios import Scenario, ScenarioResult, ScenarioEntry, ScenarioSummary
from .scenarios import simulate
from .parser import ParserError, parse_audit_file
from .inventory_edits import propose

MAX_FILE_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ImportAudit:
    contents: bytes
    filename: str
    target_os: str
    creator_id: int | None


def parse_inventory(command: ImportAudit) -> tuple[InventoryItem, ...]:
    if len(command.contents) > MAX_FILE_BYTES:
        raise AuditError("file_too_large", "Лимит файла аудита: 10 МиБ", 413)
    validate_upload_filename(command.filename)
    try:
        frame = parse_audit_file(command.contents, command.filename)
    except ParserError as exc:
        raise AuditError("invalid_inventory", str(exc)) from exc
    for column, limit in (("user_fullname", 255), ("current_os", 100)):
        frame[column] = (
            frame[column].astype("string").fillna("").str.strip() if column in frame else ""
        )
        invalid = frame[column].str.len() > limit
        if invalid.any():
            line = int(invalid.to_numpy().nonzero()[0][0]) + 2
            raise AuditError(
                "invalid_inventory",
                f"{column}: не больше {limit} символов (строка {line})",
            )
    frame["installed_software"] = frame["installed_software"].astype("string").fillna("")
    return tuple(
        InventoryItem(
            workstation_id=str(row.workstation_id),
            department=str(row.department),
            ram_gb=int(row.ram_gb),
            cpu_cores=int(row.cpu_cores),
            disk_gb=int(row.disk_gb),
            installed_software=tuple(
                dict.fromkeys(
                    s.strip() for s in row.installed_software.split(";") if s.strip()
                )
            ),
            user_fullname=row.user_fullname or None,
            current_os=row.current_os or None,
        )
        for row in frame.itertuples(index=False)
    )


def validate_upload_filename(filename: str) -> None:
    if not filename:
        raise AuditError("invalid_filename", "Не указано имя файла")

    if len(filename) > 255:
        raise AuditError("invalid_filename", "Слишком длинное имя файла")

    if filename in {".", ".."}:
        raise AuditError("invalid_filename", "Недопустимое имя файла")

    if "/" in filename or "\\" in filename:
        raise AuditError("invalid_filename", "Путь к файлу недопустим")

    if any(ord(char) < 32 or ord(char) == 127 for char in filename):
        raise AuditError("invalid_filename", "Имя файла содержит недопустимые символы")

def upload_projection(result: Evaluation) -> WorkstationUploadResult:
    item = result.item
    return WorkstationUploadResult(
        workstation_id=item.workstation_id,
        department=item.department,
        user_fullname=item.user_fullname,
        status=result.status,
        wave=result.wave,
        score=result.score,
        hardware_issues=list(result.hardware_issues),
        installed_software=list(item.installed_software),
        blocking_software=[
            issue.description()
            for issue in result.software_issues
        ],
    )


def impact_token(results: tuple[Evaluation, ...]) -> str:
    signature = sha256()
    for row in sorted(results, key=lambda r: r.item.workstation_id):
        signature.update(repr((row.item.workstation_id, row.wave, row.score,
                               row.hardware_issues, row.software_issues)).encode())
    return signature.hexdigest()


def assess_items(context, items) -> tuple[Evaluation, ...]:
    return tuple(evaluate(item, context.group_targets[item.department], context.policies[item.department],
                          context.catalogs[context.group_targets[item.department].id]) for item in items)


class AuditService:
    def __init__(self, uow: AuditUnitOfWork):
        self.uow = uow

    def grants(self, audit_id: int, owner_id: int | None) -> list[AuditGrantRead]:
        self.uow.audits.managed(audit_id, owner_id)
        return self.uow.audits.grants(audit_id)

    def access_events(self, audit_id: int, owner_id: int | None) -> list[AuditAccessEventRead]:
        self.uow.audits.managed(audit_id, owner_id)
        return self.uow.audits.access_events(audit_id)

    def grant_read(self, audit_id: int, actor_id: int, *, admin: bool, email: str) -> AuditGrantRead:
        with self.uow:
            audit = self.uow.audits.managed(audit_id, None if admin else actor_id, lock=True)
            recipient = self.uow.audits.active_recipient(email)
            if recipient.id == audit.created_by or recipient.role.value == "admin":
                raise AuditError("already_has_access", "У этого пользователя уже есть доступ к проверке", 409)
            return self.uow.audits.grant(audit_id, recipient, actor_id)

    def revoke_read(self, audit_id: int, actor_id: int, user_id: int, *, admin: bool) -> None:
        with self.uow:
            self.uow.audits.managed(audit_id, None if admin else actor_id, lock=True)
            self.uow.audits.revoke(audit_id, user_id, actor_id)

    def import_audit(self, command: ImportAudit) -> AuditUploadResponse:
        items = parse_inventory(command)
        with self.uow:
            return self.stage_import(command, items)

    def stage_import(self, command: ImportAudit, items: tuple[InventoryItem, ...], *, source_audit_id: int | None = None,
                     expected_impact: str | None = None) -> AuditUploadResponse:
        """Stage inside a caller-owned transaction when composing use cases."""
        context = self.uow.audits.load_context(
            command.target_os, {item.department for item in items}, command.creator_id,
        )
        results = assess_items(context, items)
        if expected_impact and impact_token(results) != expected_impact:
            raise AuditError("stale_impact", "Результат пересчёта изменился. Обновите предпросмотр.", 409)
        summary = AuditSessionSummary(
            total=len(results),
            ready=sum(r.status == "ready" for r in results),
            upgrade_required=sum(r.status == "upgrade_required" for r in results),
            blocked=sum(r.status == "blocked" for r in results),
            waves={
                f"wave_{wave}": sum(r.wave == wave for r in results)
                for wave in (1, 2, 3)
            },
        )
        audit = self.uow.audits.save(
            command.filename, command.creator_id, context, results, summary, source_audit_id
        )
        # Validate and detach before commit: projection failures must roll back.
        response = AuditUploadResponse(
            id=audit.id,
            session_id=audit.id,
            filename=audit.filename,
            target_os=context.target.name,
            created_at=audit.created_at,
            summary=summary,
            rules_version=CURRENT_RULES_VERSION,
            workstations=[upload_projection(r) for r in results],
        )
        return response

    def plan(self, audit_id: int, user_id: int, admin: bool) -> PlanView:
        row, editable = self.uow.audits.plan(audit_id, user_id, admin)
        return PlanView.model_validate(dict(revision=row.revision if row else 0,
                                           tasks=row.tasks if row else {}, editable=editable))

    def save_plan(self, audit_id: int, owner: int | None, change: PlanUpdate) -> PlanView:
        with self.uow:
            self.uow.audits.save_plan(audit_id, owner, change.model_dump(mode="json")["tasks"], change.revision)
        return PlanView(**change.model_dump(mode="json"), editable=True)

    def station_history(self, audit_id: int, owner_id: int, station: str) -> list[dict]:
        return self.uow.audits.station_history(audit_id, owner_id, station)

    @staticmethod
    def _inventory(source: AuditSessionRead) -> tuple[InventoryItem, ...]:
        return tuple(InventoryItem(
            row.workstation_ext_id, row.department or "Общий", row.ram_gb, row.cpu_cores,
            row.disk_gb, tuple(row.installed_software or []), row.user_fullname, row.current_os,
        ) for row in source.workstations)

    def software_impact(self, audit_id: int, user_id: int, department: str, software: str) -> dict:
        from .rule_impact import simulate_exact_allow
        audit = self.uow.audits.managed(audit_id, user_id)
        source = self.get(audit_id, user_id)
        return simulate_exact_allow(audit, department, software, self._inventory(source))

    def restore(self, audit_id: int, user_id: int) -> AuditUploadResponse:
        with self.uow:
            current = self.uow.audits.managed(audit_id, user_id, lock=True)
            if not current.source_audit_id:
                raise AuditError("no_source", "У этой проверки нет предыдущего снимка", 409)
            source = self.get(current.source_audit_id, user_id)
            command = ImportAudit(b"", source.filename, source.target_os_name, user_id)
            return self.stage_import(command, self._inventory(source), source_audit_id=audit_id)

    def scenarios(self, audit_id: int, user_id: int, entry: ScenarioEntry | None = None) -> list[ScenarioSummary]:
        with self.uow:
            stored = self.uow.audits.scenarios(audit_id, user_id, entry.model_dump() if entry else None)
            if not stored:
                return []
            source = self.get(audit_id, user_id)
            items = self._inventory(source)
            context = self.uow.audits.load_context(source.target_os_name, {r.department for r in items}, user_id)
            summaries = []
            for record in stored:
                option = ScenarioEntry.model_validate(record)
                result, _ = simulate(items, context, option.options)
                summaries.append(ScenarioSummary(**record, before=result.before, after=result.after,
                                                 count=len(result.changes),
                                                 upgrade_cost=result.upgrade.cost if result.upgrade else None))
            return summaries

    def scenario(self, audit_id: int, user_id: int, command: Scenario) -> ScenarioResult:
        with self.uow:
            source = self.get(audit_id, user_id)
            items = self._inventory(source)
            if not items:
                raise AuditError("empty_inventory", "В проверке нет рабочих мест", 422)
            context = self.uow.audits.load_context(source.target_os_name, {r.department for r in items}, user_id)
            result, proposed = simulate(items, context, command)
            if command.confirm:
                if command.minimum_ram is not None or command.confirm != result.fingerprint or not result.changes:
                    raise AuditError("scenario_stale", "Обновите расчёт и проверьте изменения", 409)
                saved = self.stage_import(ImportAudit(b"", source.filename, source.target_os_name, user_id),
                                          proposed, source_audit_id=source.id)
                if [saved.summary.ready, saved.summary.upgrade_required, saved.summary.blocked] != result.after:
                    raise AuditError("scenario_stale", "Правила изменились. Повторите расчёт", 409)
                result.saved_id = saved.id
            return result

    def recheck(self, audit_id: int, creator_id: int, *, admin: bool, target_os: str | None,
                workstation_id: str | None = None, updates: InventoryUpdates | None = None) -> AuditUploadResponse:
        with self.uow:
            source = self.get(audit_id, None if admin else creator_id)
            if not source.workstations:
                raise AuditError("empty_inventory", "В исходном реестре нет рабочих мест", 422)
            items = self._inventory(source)
            if workstation_id is not None and updates is not None:
                change = InventoryChange(reason="Ручная правка", selector=InventorySelector(workstation_ids=[workstation_id]), updates=updates)
                items, preview = propose(items, [change])
                if not preview["affected_rows"]:
                    raise AuditError("no_changes", "Значения рабочего места не изменились", 422)
            command = ImportAudit(b"", source.filename, target_os or source.target_os_name, creator_id)
            return self.stage_import(command, items, source_audit_id=source.id)

    def latest(self, owner_id: int | None = None) -> AuditSessionRead | None:
        return self.uow.audits.read(owner_id=owner_id, include_shared=True)

    def compare(self, audit_id: int, owner_id: int | None, *, kind: ComparisonFilter, search: str, offset: int, limit: int) -> AuditComparison:
        audit = self.get(audit_id, owner_id, include_shared=True)
        if audit.source_audit_id is None:
            raise AuditError("comparison_unavailable", "У этой проверки нет исходного результата", 404)
        source = self.get(audit.source_audit_id, owner_id, include_shared=True)
        return compare_audits(audit, source, kind=kind, search=search, offset=offset, limit=limit)

    def history(self, owner_id: int | None = None) -> list[AuditSessionListItem]:
        return self.uow.audits.history(owner_id, include_shared=True)

    def get(self, session_id: int, owner_id: int | None = None, *, include_shared: bool = False) -> AuditSessionRead:
        result = self.uow.audits.read(session_id, owner_id=owner_id, include_shared=include_shared)
        if result is None:
            raise AuditError("audit_not_found", "Сессия аудита не найдена", 404)
        return result
