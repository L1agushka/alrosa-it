"""
Админка: управление пользователями.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy import func
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...core.security import hash_password
from ...dependencies.auth import require_admin
from ...models import Department, User
from ...schemas import UserRead, UserCreate, UserRoleUpdate
from ...schemas.auth import InviteCreate, InviteRead, UserAccessUpdate
from ...services.account_access import AccessChangeError, update_account_access
from ...services.registration import AccountAlreadyExists, issue_invitation, revoke_invitation


router = APIRouter()
AccountId = Annotated[int, Path(gt=0, le=2_147_483_647)]


@router.post("/invites", response_model=InviteRead, status_code=201, summary="Выпустить приглашение")
def create_invite(
    body: InviteCreate,
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return issue_invitation(db, body.email)
    except AccountAlreadyExists:
        raise HTTPException(status_code=409, detail="Учётная запись с этой почтой уже существует") from None


@router.post("/invites/revoke", status_code=204, summary="Отозвать приглашение")
def cancel_invite(
    body: InviteCreate,
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    revoke_invitation(db, body.email)


@router.get("/users", response_model=list[UserRead], summary="Список пользователей")
def list_users(
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    return db.query(User).order_by(User.id).all()


@router.post("/users", response_model=UserRead, status_code=201, summary="Создать пользователя")
def create_user(
    body: UserCreate,
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    email = body.email.lower()
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=400, detail="Пользователь с таким email уже существует")
    if body.department_id is not None and not db.get(Department, body.department_id):
        raise HTTPException(status_code=422, detail="Подразделение не найдено")
    user = User(
        email=email,
        hashed_password=hash_password(body.password.get_secret_value()),
        full_name=body.full_name,
        role=body.role,
        department_id=body.department_id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.patch("/users/{user_id}/role", response_model=UserRead, summary="Изменить роль")
def update_role(
    user_id: AccountId,
    body: UserRoleUpdate,
    current: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return update_account_access(db, current, user_id, role=body.role)
    except AccessChangeError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None


@router.patch("/users/{user_id}/access", response_model=UserRead, summary="Блокировка учётной записи")
def update_access(
    user_id: AccountId,
    body: UserAccessUpdate,
    current: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return update_account_access(db, current, user_id, is_active=body.is_active)
    except AccessChangeError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message) from None
