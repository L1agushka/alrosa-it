from copy import deepcopy
from hashlib import sha256
from json import dumps
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert
from ..core.config import settings
from ..models.group_policy import GroupPolicy
from ..schemas.group_policy import PolicySettings
from ..domain.policy_defaults import DEFAULT_RULES
from ..domain.errors import AuditError


def normalize_group(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 255:
        raise ValueError("Название группы должно содержать от 1 до 255 символов")
    return name


def policy_scope(owner_id: int | None) -> int:
    return (owner_id or 0) if settings.deployment_mode == "showcase" else 0


def get_policy(db: Session, group: str, *, owner_id: int | None = None, lock: bool = False) -> GroupPolicy:
    group = normalize_group(group)
    scope = policy_scope(owner_id)
    query = db.query(GroupPolicy).filter_by(group_name=group, workspace_owner_id=scope)
    policy = query.first()
    if policy is None:
        if settings.deployment_mode in {"production", "showcase"} and not lock:
            return GroupPolicy(group_name=group, settings=PolicySettings().model_dump(), rules=deepcopy(DEFAULT_RULES))
        db.execute(insert(GroupPolicy).values(group_name=group, workspace_owner_id=scope,
            settings=PolicySettings().model_dump(), rules=deepcopy(DEFAULT_RULES))
            .on_conflict_do_nothing(index_elements=[GroupPolicy.workspace_owner_id, GroupPolicy.group_name]))
    if lock:
        query = query.with_for_update().populate_existing()
    return query.one()


def revision(value: dict) -> str:
    return sha256(dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def verify_revision(value: dict, expected: str | None) -> None:
    if expected is not None and expected != f'"{revision(value)}"':
        raise AuditError("policy_changed", "Настройки уже изменились в другой вкладке или у коллеги.", 412)


def policy_dict(policy: GroupPolicy) -> dict:
    return {"group_name": policy.group_name, "settings": policy.settings, "rules": policy.rules,
            "settings_revision": revision(policy.settings)}
