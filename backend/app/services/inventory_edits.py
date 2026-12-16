"""Typed prompt proposals are materialized locally; the model never writes rows."""
from dataclasses import asdict, replace
import csv
from io import StringIO
from ..domain.audit import InventoryItem
from ..domain.errors import AuditError
from ..schemas.assistant import InventoryAddition, InventoryChange


def propose(
    items: tuple[InventoryItem, ...], changes: list[InventoryChange],
    additions: list[InventoryAddition] | None = None, employee_names: dict[str, str] | None = None,
) -> tuple[tuple[InventoryItem, ...], dict]:
    updated = list(items)
    ids = {item.workstation_id for item in items}
    assigned = {}
    for change in changes:
        scope = change.selector
        if set(scope.workstation_ids) - ids:
            raise AuditError("unknown_workstations", "В предложении есть номера мест, которых нет в реестре", 422)
        values = change.updates.model_dump(exclude_unset=True)
        if any(ord(char) < 32 or ord(char) == 127 for char in values.get("department", "")):
            raise AuditError("invalid_department", "Название подразделения должно быть одной строкой", 422)
        if "installed_software" in values:
            values["installed_software"] = tuple(dict.fromkeys(name.strip() for name in values["installed_software"]))
        matched = 0
        # Each selector refers to the original snapshot, even after a department move.
        for index, item in enumerate(items):
            if scope.department and item.department != scope.department:
                continue
            if scope.workstation_ids and item.workstation_id not in scope.workstation_ids:
                continue
            if scope.user_fullname and (item.user_fullname or "").casefold() != scope.user_fullname.casefold():
                continue
            for field, value in values.items():
                key = (index, field)
                if key in assigned and assigned[key] != value:
                    raise AuditError("conflicting_changes", "Одному полю назначены разные значения. Уточните правку.", 422)
                assigned[key] = value
            updated[index] = replace(updated[index], **values)
            matched += 1
        if scope.user_fullname and matched > 1 and not scope.workstation_ids:
            raise AuditError("ambiguous_employee", "Найдено несколько рабочих мест сотрудника. Укажите номер ПК.", 422)
        if scope.workstation_ids and matched != len(set(scope.workstation_ids)):
            raise AuditError("partial_selection", "Часть номеров не соответствует выбранному отделу или сотруднику.", 422)
        if not matched:
            raise AuditError("empty_selection", "Предложение не нашло подходящих строк. Уточните подразделение или номер места", 422)
    differences = []
    changed_count = 0
    for before, after in zip(items, updated):
        if before == after:
            continue
        changed_count += 1
        if len(differences) < 50:
            a, b = asdict(before), asdict(after)
            differences.append({"workstation_id": before.workstation_id,
                "fields": [{"field": key, "before": a[key], "after": b[key]} for key in a if a[key] != b[key]]})
    additions = additions or []
    names = employee_names or {}
    if names.keys() - {row.workstation_id for row in additions}:
        raise AuditError("unknown_employee_row", "Имя можно указать только для добавляемого рабочего места", 422)
    new_rows = []
    occupied = {value.casefold() for value in ids}
    for addition in additions:
        key = addition.workstation_id.casefold()
        if key in occupied:
            raise AuditError("duplicate_workstation", f"Рабочее место {addition.workstation_id} уже есть в реестре или предложении", 422)
        occupied.add(key)
        fields = addition.model_dump()
        fields["installed_software"] = tuple(dict.fromkeys(name.strip() for name in addition.installed_software if name.strip()))
        item = InventoryItem(**fields, user_fullname=names.get(addition.workstation_id, "").strip() or None)
        new_rows.append(asdict(item))
        updated.append(item)
    if any(";" in name for item in updated for name in item.installed_software):
        raise AuditError("invalid_program_name", "Передайте каждую программу отдельным элементом списка.", 422)
    return tuple(updated), {"affected_rows": changed_count + len(new_rows), "updated_rows": changed_count,
                            "total_rows": len(items), "additions": new_rows, "sample": differences, "sample_limit": 50}


def inventory_csv(items: tuple[InventoryItem, ...]) -> bytes:
    output = StringIO()
    columns = ["workstation_id", "department", "ram_gb", "cpu_cores", "disk_gb", "installed_software", "user_fullname", "current_os"]
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for item in items:
        row = asdict(item)
        row["installed_software"] = ";".join(item.installed_software)
        writer.writerow(row)
    return output.getvalue().encode("utf-8-sig")
