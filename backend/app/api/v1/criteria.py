"""
Управление весами критериев.
"""
from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...dependencies.auth import require_viewer, require_analyst, require_audit_revision
from ...models import User, CriteriaWeight
from ...schemas import CriteriaWeightRead, CriteriaWeightUpdate


from ...models import AuditSession, Workstation, Department, OperatingSystem
from ...models.group_policy import GroupPolicy
from ...schemas.group_policy import PolicySettings
from ...services.group_policy import get_policy, policy_dict, policy_scope, verify_revision
from pydantic import BaseModel, Field

router = APIRouter()


class GroupCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r'^[^\x00-\x1f\x7f]+$')


@router.post("/groups", status_code=201)
def create_group(body: GroupCreate, current: Annotated[User, Depends(require_audit_revision)], db: Annotated[Session, Depends(get_db)]):
    try:
        policy = get_policy(db, body.name, owner_id=current.id, lock=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return policy_dict(policy)


@router.get("/groups")
def list_group_policies(
    current: Annotated[User, Depends(require_viewer)],
    db: Annotated[Session, Depends(get_db)],
):
    names = {"Общий"}
    scope = policy_scope(current.id)
    workstations = db.query(Workstation.department)
    if scope:
        workstations = workstations.join(AuditSession, Workstation.audit_session_id == AuditSession.id).filter(AuditSession.created_by == current.id)
    else:
        names.update(name for name, in db.query(Department.name) if name)
    names.update(name for name, in workstations.distinct() if name)
    names.update(name for name, in db.query(GroupPolicy.group_name).filter(GroupPolicy.workspace_owner_id == scope))
    policies = [get_policy(db, name, owner_id=current.id) for name in sorted(names)]
    db.commit()
    return [policy_dict(policy) for policy in policies]


@router.put("/groups")
@router.put("/groups/{group:path}")
def update_group_policy(
    group: str,
    body: PolicySettings,
    current: Annotated[User, Depends(require_audit_revision)],
    db: Annotated[Session, Depends(get_db)],
    expected: Annotated[str | None, Header(alias="If-Match")] = None,
):
    if body.target_os is not None and not db.query(OperatingSystem.id).filter_by(name=body.target_os).first():
        raise HTTPException(422, "Выбранная ОС отсутствует в справочнике")
    try:
        policy = get_policy(db, group, owner_id=current.id, lock=True)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    verify_revision(policy.settings, expected)
    policy.settings = body.model_dump()
    db.commit()
    return policy_dict(policy)


@router.get("/weights", response_model=list[CriteriaWeightRead], summary="Архив общих весов", deprecated=True)
def list_weights(
    _: Annotated[User, Depends(require_viewer)],
    db: Annotated[Session, Depends(get_db)],
):
    return db.query(CriteriaWeight).order_by(CriteriaWeight.id).all()


@router.put("/weights/{code}", deprecated=True)
def update_weight(
    code: str,
    body: CriteriaWeightUpdate,
    _: Annotated[User, Depends(require_analyst)],
):
    raise HTTPException(410, "Общие веса больше не применяются. Используйте PUT /criteria/groups/{group}.")
