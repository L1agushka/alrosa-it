"""Preview against the same current policies on both sides. No database writes."""
from dataclasses import replace
from hashlib import sha256
from ..domain.audit import InventoryItem, evaluate
from ..repositories.audit import AuditContext
from ..domain.errors import AuditError
from ..schemas.scenarios import Hardware, Scenario, ScenarioResult, Transition, Upgrade, UpgradePreview


def requirements(context: AuditContext, item: InventoryItem) -> Hardware:
    target = context.group_targets[item.department]
    policy = context.policies[item.department]
    return Hardware(ram=max(target.min_ram_gb, policy.min_ram or 0),
                    cores=max(target.min_cpu_cores, policy.min_cores or 0),
                    disk=max(target.min_disk_gb, policy.min_disk or 0))


def specs(item: InventoryItem) -> Hardware:
    return Hardware(ram=item.ram_gb, cores=item.cpu_cores, disk=item.disk_gb)


def reasons(result):
    return [*result.hardware_issues, *(r.description() for r in result.software_issues)]


def upgrades(items: tuple[InventoryItem, ...], context: AuditContext, option: Upgrade):
    focus = next((item for item in items if item.workstation_id == option.station), None)
    if not focus:
        raise AuditError("missing_station", "Выберите рабочее место из этой проверки", 422)
    required = requirements(context, focus)
    keys = ("ram", "cores", "disk")
    def missing(item):
        current = specs(item)
        return tuple(k for k in keys if getattr(current, k) < getattr(required, k))

    deficit = missing(focus)
    original = specs(focus)
    if option.targets and option.scope != "budget" and any(
        getattr(option.targets, k) < getattr(original, k) for k in keys
    ):
        raise AuditError("downgrade", "Характеристики нельзя уменьшить", 422)
    similar = [item for item in items if item.department == focus.department and deficit and missing(item) == deficit]
    pool = items if option.scope == "budget" else similar if option.scope == "similar" else [focus]
    choices = []
    for item in pool:
        goal = option.targets or requirements(context, item)
        if option.scope == "similar" and option.targets:
            # A value copied from the focus PC is not an instruction to upgrade its neighbours.
            goal = Hardware(**{k: getattr(goal, k) if getattr(goal, k) > getattr(original, k) else 0 for k in keys})
        updated = replace(item, ram_gb=max(item.ram_gb, goal.ram), cpu_cores=max(item.cpu_cores, goal.cores),
                          disk_gb=max(item.disk_gb, goal.disk))
        if item == updated:
            continue
        if option.scope == "budget":
            target = context.group_targets[item.department]
            policy, catalog = context.policies[item.department], context.catalogs[target.id]
            if evaluate(updated, target, policy, catalog).wave != 1 or evaluate(item, target, policy, catalog).wave == 1:
                continue
        old, new = specs(item), specs(updated)
        cost = sum(getattr(option.prices, k) for k in keys if getattr(old, k) != getattr(new, k))
        choices.append((cost, item.workstation_id, updated))
    # Each eligible PC adds exactly one ready place. Cheapest first maximizes count.
    selected, spent = {}, 0
    for cost, station, updated in sorted(choices, key=lambda row: row[:2]):
        if option.scope == "budget" and spent + cost > option.budget:
            break
        selected[station] = (updated, cost)
        spent += cost
    return selected, required, len(similar), spent, len(choices)


def simulate(items: tuple[InventoryItem, ...], context: AuditContext,
             command: Scenario) -> tuple[ScenarioResult, tuple[InventoryItem, ...]]:
    before, after, changes, proposed = [0]*3, [0]*3, [], []
    digest = sha256(command.model_dump_json(exclude={"confirm"}).encode())
    detail = None
    selected = {}
    if command.upgrade:
        selected, required, similar, spent, eligible = upgrades(items, context, command.upgrade)
    for item in sorted(items, key=lambda row: row.workstation_id):
        target = context.group_targets[item.department]
        policy = context.policies[item.department]
        catalog = context.catalogs[target.id]
        base = evaluate(item, target, policy, catalog)
        candidate, cost = selected.get(item.workstation_id, (item, 0))
        if command.department in (None, item.department):
            if command.ram:
                candidate = replace(candidate, ram_gb=max(item.ram_gb, command.ram))
            if command.software and command.replacement and command.software in item.installed_software:
                candidate = replace(candidate, installed_software=tuple(dict.fromkeys(
                    command.replacement if s == command.software else s for s in item.installed_software)))
            if command.minimum_ram:
                policy = replace(policy, min_ram=command.minimum_ram)
        result = evaluate(candidate, target, policy, catalog)
        if command.upgrade and item.workstation_id == command.upgrade.station:
            detail = UpgradePreview(required=required, proposed=specs(candidate), os=target.name,
                                    before=base.wave, after=result.wave, reasons=reasons(result),
                                    similar=similar, cost=spent, eligible=eligible)
        before[base.wave-1] += 1
        after[result.wave-1] += 1
        proposed.append(candidate)
        digest.update(repr((base, result)).encode())
        if base != result:
            changes.append(Transition(id=item.workstation_id, before=base.wave, after=result.wave,
                                      reasons=reasons(result),
                                      hardware=specs(candidate) if command.upgrade else None,
                                      cost=cost if command.upgrade else None))
    return ScenarioResult(upgrade=detail, before=before, after=after, changes=changes, fingerprint=digest.hexdigest()), tuple(proposed)
