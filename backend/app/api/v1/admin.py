"""
Админка: управление пользователями.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...core.security import hash_password
from ...dependencies.auth import require_admin
from ...models import User, UserRole
from ...schemas import UserRead, UserCreate, UserRoleUpdate
from ...schemas.auth import InviteCreate, InviteRead
from ...services.registration import AccountAlreadyExists, issue_invitation


router = APIRouter()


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
    user = User(
        email=email,
        hashed_password=hash_password(body.password),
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
    user_id: int,
    body: UserRoleUpdate,
    _: Annotated[User, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    user.role = body.role
    db.commit()
    db.refresh(user)
    return user
