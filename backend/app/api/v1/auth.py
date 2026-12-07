"""
Аутентификация: выдача JWT, refresh, /me.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from sqlalchemy.orm import Session

from ...core.database import get_db
from ...core.security import (
    create_access_token,
    create_refresh_token,
    session_claims,
    verify_password,
)
from ...dependencies.auth import get_current_user
from ...models import User
from ...schemas import Token, TokenRefresh, UserRead
from ...schemas.auth import Registration
from ...services.registration import InvalidInvitation, register_account


router = APIRouter()


@router.post("/token", response_model=Token, summary="Авторизация")
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
):
    email = form.username.strip()
    user = db.query(User).filter(User.email == email).first()
    if user is None and email.lower() != email:
        user = db.query(User).filter(User.email == email.lower()).first()
    if not user or not user.is_active or "\x00" in form.password or not verify_password(form.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный email или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return _tokens_for(user.id, user.auth_version)


@router.post("/register", response_model=Token, status_code=201, summary="Принять приглашение")
def register(body: Registration, db: Annotated[Session, Depends(get_db)]):
    try:
        user_id = register_account(db, body)
    except InvalidInvitation:
        raise HTTPException(status_code=400, detail="Приглашение недействительно") from None
    return _tokens_for(user_id, 0)


def _tokens_for(user_id: int, auth_version: int) -> Token:
    return Token(
        access_token=create_access_token(user_id, auth_version),
        refresh_token=create_refresh_token(user_id, auth_version),
    )


@router.post("/refresh", response_model=Token, summary="Обновить access по refresh")
def refresh(body: TokenRefresh, db: Annotated[Session, Depends(get_db)]):
    try:
        user_id, version = session_claims(body.refresh_token, "refresh")
    except JWTError:
        raise HTTPException(status_code=401, detail="Невалидный refresh-токен") from None
    user = db.get(User, user_id)
    if not user or not user.is_active or user.auth_version != version:
        raise HTTPException(status_code=401, detail="Пользователь недоступен")
    return _tokens_for(user.id, user.auth_version)


@router.get("/me", response_model=UserRead, summary="Текущий пользователь")
def me(current: Annotated[User, Depends(get_current_user)]):
    return current
