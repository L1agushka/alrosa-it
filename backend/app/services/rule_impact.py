"""Read-only scenario against the rule basis saved with a specific audit."""
from collections import Counter
from dataclasses import replace

from ..domain.audit import CURRENT_RULES_VERSION, CatalogRule, GroupPolicy, LocalRule, TargetOS, Weights, evaluate
from ..domain.errors import AuditError


def simulate_exact_allow(audit, department, software, items):
    basis = audit.rule_basis or {}
    if audit.rules_version != CURRENT_RULES_VERSION or department not in basis.get("policies", {}):
        raise AuditError("rule_basis_unavailable", "Для этой группы нужен снимок с актуальной версией правил", 409)

    raw = basis["policies"][department]
    target = TargetOS(**basis["group_targets"][department])
    catalog = {name: CatalogRule(**rule) for name, rule in basis["catalogs_by_os"][str(target.id)].items()}
    policy = GroupPolicy(raw["min_ram"], raw["min_cores"], raw["min_disk"], raw["max_gap"], Weights(**raw["weights"]),
                         tuple(LocalRule(**rule) for rule in raw["rules"]))
    name = software.strip().lower()
    alternatives = tuple(rule for rule in policy.rules if rule.pattern.lower() != name)
    changed = replace(policy, rules=(LocalRule(name, "native_ready", "", "", 0), *alternatives))
    before, after, sample = Counter(), Counter(), []
    for item in items:
        if item.department != department or name not in {entry.lower() for entry in item.installed_software}:
            continue
        original = evaluate(item, target, policy, catalog)
        scenario = evaluate(item, target, changed, catalog)
        before[original.status] += 1
        after[scenario.status] += 1
        if original.status != scenario.status and len(sample) < 10:
            sample.append({"id": item.workstation_id, "before": original.status, "after": scenario.status})
    if not before:
        raise AuditError("software_not_found", "В этом подразделении нет ПО с указанным точным названием", 422)
    return {"audit_id": audit.id, "matched": sum(before.values()), "before": dict(before), "after": dict(after), "sample": sample}
