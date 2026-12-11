"""Compare two saved results by their external workstation identifiers."""

from ..schemas.audit import AuditSessionRead, WorkstationRead
from ..schemas.audit_comparison import AuditComparison, ChangedWorkstation, ChangeKind, ComparisonFilter

ORDER: tuple[ChangeKind, ...] = ("worse", "improved", "added", "removed", "details")
STATUS_ORDER = {"ready": 0, "upgrade_required": 1, "blocked": 2}


def reasons(row: WorkstationRead | None) -> list[str]:
    if not row or not row.assessment:
        return []
    assessment = row.assessment
    return sorted(set(assessment.hardware_issues or []) | {issue.message for issue in assessment.blockers})


def installed(row: WorkstationRead) -> set[str]:
    return {name.strip().casefold() for name in row.installed_software or []}


def assessed_target(row: WorkstationRead | None, fallback: str) -> str | None:
    if row and row.assessment:
        return row.assessment.target_os_name or fallback
    return None


def compare_audits(
    current: AuditSessionRead,
    source: AuditSessionRead,
    *,
    kind: ComparisonFilter,
    search: str,
    offset: int,
    limit: int,
) -> AuditComparison:
    before = {row.workstation_ext_id: row for row in source.workstations}
    after = {row.workstation_ext_id: row for row in current.workstations}
    counts = dict.fromkeys(ORDER, 0)
    matches: dict[ChangeKind, list[ChangedWorkstation]] = {key: [] for key in ORDER}
    unchanged = 0
    query = search.strip().casefold()
    same_rules_version = current.rules_version == source.rules_version

    for workstation_id in sorted(before.keys() | after.keys(), key=lambda key: (key.casefold(), key)):
        old, new = before.get(workstation_id), after.get(workstation_id)
        old_status = old.assessment.status.value if old and old.assessment else None
        new_status = new.assessment.status.value if new and new.assessment else None
        old_target = assessed_target(old, source.target_os_name)
        new_target = assessed_target(new, current.target_os_name)
        old_reasons, new_reasons = reasons(old), reasons(new)
        fields = []
        if old is None:
            change: ChangeKind = "added"
        elif new is None:
            change = "removed"
        else:
            for field in ("department", "current_os", "ram_gb", "cpu_cores", "disk_gb"):
                if getattr(old, field) != getattr(new, field):
                    fields.append(field)
            if installed(old) != installed(new):
                fields.append("installed_software")
            if old_target is not None and new_target is not None and old_target != new_target:
                fields.append("target_os")
            if old_status is not None and new_status is not None and old_status != new_status:
                change = "worse" if STATUS_ORDER[new_status] > STATUS_ORDER[old_status] else "improved"
            elif fields or old_status != new_status or (same_rules_version and old_reasons != new_reasons):
                change = "details"
            else:
                unchanged += 1
                continue

        counts[change] += 1
        if kind != "all" and kind != change:
            continue
        old_group, new_group = old.department if old else None, new.department if new else None
        if query and not any(query in value.casefold() for value in (workstation_id, old_group or "", new_group or "")):
            continue
        matches[change].append(ChangedWorkstation(
            workstation_id=workstation_id,
            department_before=old_group,
            department_after=new_group,
            status_before=old_status,
            status_after=new_status,
            target_os_before=old_target,
            target_os_after=new_target,
            kind=change,
            changed_fields=fields,
            reasons_before=old_reasons,
            reasons_after=new_reasons,
        ))

    filtered = [row for key in ORDER for row in matches[key]]
    return AuditComparison(
        audit_id=current.id, source_id=source.id, rules_version=current.rules_version,
        source_rules_version=source.rules_version, counts=counts, unchanged=unchanged,
        matching=len(filtered), offset=offset, limit=limit, rows=filtered[offset:offset + limit],
    )
