"""Typed prompt proposals are materialized locally; the model never writes rows."""
from dataclasses import asdict, replace
import csv
from io import StringIO
from ..domain.audit import InventoryItem
from ..domain.errors import AuditError
from ..schemas.assistant import InventoryChange


def propose(items: tuple[InventoryItem, ...], changes: list[InventoryChange]) -> tuple[tuple[InventoryItem, ...], dict]:
    updated = list(items)
    ids = {item.workstation_id for item in items}
    groups = {item.department for item in items}
    for change in changes:
        scope = change.selector
        if set(scope.workstation_ids) - ids:
            raise AuditError("unknown_workstations", "В предложении есть номера мест, которых нет в реестре", 422)
        values = change.updates.model_dump(exclude_unset=True)
        if "department" in values and values["department"] not in groups:
            raise AuditError("unknown_department", "Сначала создайте и настройте новую группу в самостоятельном анализе", 422)
        if "installed_software" in values:
            values["installed_software"] = tuple(dict.fromkeys(name.strip() for name in values["installed_software"]))
        matched = 0
        for index, item in enumerate(updated):
            if scope.department and item.department != scope.department:
                continue
            if scope.workstation_ids and item.workstation_id not in scope.workstation_ids:
                continue
            if scope.user_fullname and (item.user_fullname or "").casefold() != scope.user_fullname.casefold():
                continue
            updated[index] = replace(item, **values)
            matched += 1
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
    return tuple(updated), {"affected_rows": changed_count, "total_rows": len(items),
                            "sample": differences, "sample_limit": 50}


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
