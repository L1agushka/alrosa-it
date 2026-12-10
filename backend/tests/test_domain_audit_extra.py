
from dataclasses import replace

import pytest

from app.domain.audit import (
    CatalogRule,
    GroupPolicy,
    InventoryItem,
    LocalRule,
    TargetOS,
    Weights,
    evaluate,
)


TARGET = TargetOS(
    id=1,
    name="Test OS",
    min_ram_gb=8,
    min_cpu_cores=4,
    min_disk_gb=100,
)

WEIGHTS = Weights(
    ram=30,
    cpu=25,
    disk=20,
    blocker_software=100,
    unknown_software=10,
)

POLICY = GroupPolicy(
    min_ram=None,
    min_cores=None,
    min_disk=None,
    max_gap=20,
    weights=WEIGHTS,
    rules=(),
)


def workstation(**changes):
    values = {
        "workstation_id": "WS-001",
        "department": "Office",
        "ram_gb": 16,
        "cpu_cores": 8,
        "disk_gb": 256,
        "installed_software": ("Known App",),
        "user_fullname": None,
        "current_os": None,
    }
    values.update(changes)
    return InventoryItem(**values)


@pytest.mark.parametrize(
    ("field", "value", "expected_issue", "expected_score"),
    [
        ("ram_gb", 7, "ОЗУ", 30),
        ("cpu_cores", 3, "CPU", 25),
        ("disk_gb", 99, "Диск", 20),
    ],
)
def test_hardware_below_minimum_requires_upgrade(
    field, value, expected_issue, expected_score
):
    result = evaluate(
        workstation(**{field: value}),
        TARGET,
        POLICY,
        {"known app": CatalogRule(False, None, None)},
    )

    assert result.status == "upgrade_required"
    assert result.wave == 2
    assert result.score == expected_score
    assert any(expected_issue in issue for issue in result.hardware_issues)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("ram_gb", 8),
        ("cpu_cores", 4),
        ("disk_gb", 100),
    ],
)
def test_exact_hardware_minimum_is_accepted(field, value):
    result = evaluate(
        workstation(**{field: value}),
        TARGET,
        POLICY,
        {"known app": CatalogRule(False, None, None)},
    )

    assert result.status == "ready"
    assert result.wave == 1
    assert result.score == 0


@pytest.mark.parametrize(
    ("field", "configured", "actual"),
    [
        ("min_ram", 4, 7),
        ("min_cores", 2, 3),
        ("min_disk", 50, 99),
    ],
)
def test_group_policy_cannot_lower_target_os_minimum(
    field, configured, actual
):
    policy = replace(POLICY, **{field: configured})

    result = evaluate(
        workstation(**{
            {"min_ram": "ram_gb",
             "min_cores": "cpu_cores",
             "min_disk": "disk_gb"}[field]: actual
        }),
        TARGET,
        policy,
        {"known app": CatalogRule(False, None, None)},
    )

    assert result.wave == 2
    assert result.score > 0


def test_higher_group_minimum_is_applied():
    policy = replace(POLICY, min_ram=32)

    result = evaluate(
        workstation(ram_gb=16),
        TARGET,
        policy,
        {"known app": CatalogRule(False, None, None)},
    )

    assert result.wave == 2
    assert "ОЗУ: 16 (требуется 32)" in result.hardware_issues


def test_multiple_hardware_issues_accumulate_weights():
    result = evaluate(
        workstation(ram_gb=4, cpu_cores=2, disk_gb=50),
        TARGET,
        POLICY,
        {"known app": CatalogRule(False, None, None)},
    )

    assert result.wave == 2
    assert result.score == 75
    assert len(result.hardware_issues) == 3


def test_blocker_blocks_even_when_weight_is_zero():
    rule = LocalRule(
        pattern="special-app",
        status="blocker",
        alternative="Replacement",
        note="Запрещённое ПО",
        weight=0,
    )

    result = evaluate(
        workstation(installed_software=("special-app",)),
        TARGET,
        replace(POLICY, rules=(rule,)),
        {},
    )

    assert result.status == "blocked"
    assert result.wave == 3
    assert result.score == 0


def test_native_ready_exception_overrides_catalog_blocker():
    rule = LocalRule(
        pattern="special-app",
        status="native_ready",
        alternative="",
        note="Разрешено политикой",
        weight=0,
    )

    result = evaluate(
        workstation(installed_software=("special-app",)),
        TARGET,
        replace(POLICY, rules=(rule,)),
        {
            "special-app": CatalogRule(
                True, None, "Блокирующее ПО"
            )
        },
    )

    assert result.status == "ready"
    assert result.wave == 1


def test_longest_matching_local_rule_wins():
    rules = (
        LocalRule("app", "blocker", "", "Общее правило", 100),
        LocalRule("app-pro", "manual_check", "", "Точное правило", 0),
    )

    result = evaluate(
        workstation(installed_software=("app-pro",)),
        TARGET,
        replace(POLICY, rules=rules),
        {},
    )

    assert result.wave == 2
    assert result.score == 0
    assert result.software_issues[0].comment == "Точное правило"


@pytest.mark.parametrize(
    ("catalog_rule", "expected_wave"),
    [
        (CatalogRule(False, None, None), 1),
        (CatalogRule(True, None, None), 3),
        (CatalogRule(False, "Alternative", None, "web_alternative"), 2),
    ],
)
def test_catalog_status_determines_migration_wave(
    catalog_rule, expected_wave
):
    result = evaluate(
        workstation(),
        TARGET,
        POLICY,
        {"known app": catalog_rule},
    )

    assert result.wave == expected_wave


def test_unknown_software_requires_manual_check():
    result = evaluate(
        workstation(installed_software=("Unknown App",)),
        TARGET,
        POLICY,
        {},
    )

    assert result.wave == 2
    assert result.status == "upgrade_required"
    assert any(
        issue.name == "Unknown App"
        for issue in result.software_issues
    )


def test_empty_software_inventory_requires_manual_check():
    result = evaluate(
        workstation(installed_software=()),
        TARGET,
        POLICY,
        {},
    )

    assert result.status == "upgrade_required"
    assert result.wave == 2


def test_evaluation_does_not_mutate_input():
    item = workstation(
        installed_software=("Known App", "Unknown App")
    )

    original = item

    evaluate(item, TARGET, POLICY, {})

    assert item is original
    assert item.installed_software == (
        "Known App",
        "Unknown App",
    )
    assert item.ram_gb == 16
