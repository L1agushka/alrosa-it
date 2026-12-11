"""Versioned, deterministic workstation readiness rules."""

from dataclasses import dataclass
from typing import Literal, Mapping

CURRENT_RULES_VERSION = 3

Status = Literal["ready", "upgrade_required", "blocked"]
RuleStatus = Literal[
    "blocker",
    "manual_check",
    "native_ready",
    "alternative",
    "alternative_available",
    "non_target",
]


@dataclass(frozen=True, slots=True)
class InventoryItem:
    workstation_id: str
    department: str
    ram_gb: int
    cpu_cores: int
    disk_gb: int
    installed_software: tuple[str, ...]
    user_fullname: str | None = None
    current_os: str | None = None


@dataclass(frozen=True, slots=True)
class TargetOS:
    id: int
    name: str
    min_ram_gb: int
    min_cpu_cores: int
    min_disk_gb: int


@dataclass(frozen=True, slots=True)
class Weights:
    ram: int
    cpu: int
    disk: int
    blocker_software: int
    unknown_software: int


@dataclass(frozen=True, slots=True)
class LocalRule:
    pattern: str
    status: RuleStatus
    alternative: str
    note: str
    weight: int


@dataclass(frozen=True, slots=True)
class GroupPolicy:
    min_ram: int | None
    min_cores: int | None
    min_disk: int | None
    max_gap: int
    weights: Weights
    rules: tuple[LocalRule, ...]


@dataclass(frozen=True, slots=True)
class CatalogRule:
    is_blocker: bool
    analog_name: str | None
    comment: str | None
    status: str = "native_ready"


@dataclass(frozen=True, slots=True)
class SoftwareIssue:
    name: str
    alternative: str | None
    comment: str | None

    def description(self) -> str:
        return " · ".join(part for part in (self.name, self.comment, f"Вариант: {self.alternative}" if self.alternative else "") if part)[:500]


@dataclass(frozen=True, slots=True)
class Evaluation:
    item: InventoryItem
    status: Status
    wave: int
    score: float
    hardware_issues: tuple[str, ...]
    software_issues: tuple[SoftwareIssue, ...]


def evaluate(
    item: InventoryItem,
    target: TargetOS,
    policy: GroupPolicy,
    catalog: Mapping[str, CatalogRule],
    *,
    version: Literal[1, 2, 3] = CURRENT_RULES_VERSION,
) -> Evaluation:
    """Apply group rules and track whether the input needs further verification."""
    score = 0
    critical = needs_action = False
    hardware: list[str] = []
    software: list[SoftwareIssue] = []
    for value, minimum, configured, weight, label in (
        (item.ram_gb, target.min_ram_gb, policy.min_ram, policy.weights.ram, "ОЗУ"),
        (
            item.cpu_cores,
            target.min_cpu_cores,
            policy.min_cores,
            policy.weights.cpu,
            "CPU",
        ),
        (
            item.disk_gb,
            target.min_disk_gb,
            policy.min_disk,
            policy.weights.disk,
            "Диск",
        ),
    ):
        required = max(minimum, configured or minimum)
        if value < required:
            hardware.append(f"{label}: {value} (требуется {required})")
            score += weight
            critical |= weight >= 50
            needs_action = True

    unknown = 0
    for name in item.installed_software:
        normalized_name = name.lower()
        matches = []
        for rule in policy.rules:
            pattern = rule.pattern.lower()
            exact_allow = version >= 3 and rule.status == "native_ready"
            if (pattern == normalized_name if exact_allow else pattern in normalized_name):
                matches.append(rule)
        local = max(matches, key=lambda rule: len(rule.pattern)) if matches else None
        if local is not None:
            if local.status == "native_ready":
                continue
            score += local.weight
            critical |= local.status == "blocker"
            needs_action = True
            note = local.note or ("Несовместимо по правилу группы" if local.status == "blocker" else "Требуется действие по правилу группы")
            software.append(SoftwareIssue(name, local.alternative, note))
        else:
            rule = catalog.get(name.lower())
            if rule is None:
                unknown += 1
                if version >= 2:
                    software.append(SoftwareIssue(name, None, "Уточнить совместимость"))
            elif rule.is_blocker or (version >= 2 and rule.status == "blocker"):
                critical = True
                score += policy.weights.blocker_software
                software.append(SoftwareIssue(name, rule.analog_name, rule.comment or "Несовместимо с целевой ОС"))
            elif version >= 2 and rule.status != "native_ready":
                needs_action = True
                action = "Проверить веб-версию в рабочих сценариях" if rule.status == "web_alternative" else "Проверить и подготовить замену"
                software.append(SoftwareIssue(name, rule.analog_name, action))

    gap = (
        int(unknown / len(item.installed_software) * 100 + 0.5)
        if item.installed_software
        else 0
    )
    if gap > policy.max_gap:
        score += policy.weights.unknown_software
        critical |= policy.weights.unknown_software >= 50
        needs_action = True
        if version == 1:
            hardware.append(f"ПО требует проверки: {unknown} программ ({gap}%)")
    if version >= 2:
        needs_action |= bool(unknown)
        if not item.installed_software:
            needs_action = True
            software.append(SoftwareIssue("Список ПО отсутствует", None, "Добавить программы и повторить проверку"))

    status: Status = (
        "blocked" if critical else "upgrade_required" if needs_action else "ready"
    )
    return Evaluation(
        item,
        status,
        3 if critical else 2 if needs_action else 1,
        float(score),
        tuple(hardware),
        tuple(software),
    )
