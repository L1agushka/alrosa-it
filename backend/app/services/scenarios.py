"""Preview against the same current policies on both sides. No database writes."""
from dataclasses import replace
from hashlib import sha256
from ..domain.audit import InventoryItem, evaluate
from ..repositories.audit import AuditContext
from ..schemas.scenarios import Scenario, ScenarioResult, Transition


def simulate(items: tuple[InventoryItem, ...], context: AuditContext,
             command: Scenario) -> tuple[ScenarioResult, tuple[InventoryItem, ...]]:
    before, after, changes, proposed = [0]*3, [0]*3, [], []
    digest = sha256(command.model_dump_json(exclude={"confirm"}).encode())
    for item in sorted(items, key=lambda row: row.workstation_id):
        target = context.group_targets[item.department]
        policy = context.policies[item.department]
        catalog = context.catalogs[target.id]
        base = evaluate(item, target, policy, catalog)
        candidate = item
        if command.department in (None, item.department):
            if command.ram:
                candidate = replace(candidate, ram_gb=max(item.ram_gb, command.ram))
            if command.software and command.replacement and command.software in item.installed_software:
                candidate = replace(candidate, installed_software=tuple(dict.fromkeys(
                    command.replacement if s == command.software else s for s in item.installed_software)))
            if command.minimum_ram:
                policy = replace(policy, min_ram=command.minimum_ram)
        result = evaluate(candidate, target, policy, catalog)
        before[base.wave-1] += 1
        after[result.wave-1] += 1
        proposed.append(candidate)
        digest.update(repr((base, result)).encode())
        if base != result:
            changes.append(Transition(id=item.workstation_id, before=base.wave, after=result.wave,
                                      reasons=[*result.hardware_issues, *(r.description() for r in result.software_issues)]))
    return ScenarioResult(before=before, after=after, changes=changes, fingerprint=digest.hexdigest()), tuple(proposed)
