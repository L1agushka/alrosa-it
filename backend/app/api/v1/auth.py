"""
Аутентификация: выдача JWT, refresh, /me.
"""
from typing import Annotated

import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from jose import JWTError
from sqlalchemy.orm import Session

from ...core.config import settings
from ...core.database import get_db
from ...core.security import (
    create_access_token,
    create_refresh_token,
    session_claims,
    verify_password,
)
from ...dependencies.auth import get_current_user
from ...models import User
from ...schemas.auth import CurrentUserRead, Registration
from ...services.registration import InvalidInvitation, register_account
from ...services.showcase import open_guest_workspace, guest_expired, seed_register
from ...repositories.audit import AuditUnitOfWork


router = APIRouter()

def _set_auth_cookies(
    response: Response,
    user_id: int,
    auth_version: int,
) -> None:
    secure = settings.deployment_mode == "production" or (
        settings.deployment_mode == "showcase" and settings.showcase_secure_cookies
    )

    access_token = create_access_token(user_id, auth_version)
    refresh_token = create_refresh_token(user_id, auth_version)
    csrf_token = secrets.token_urlsafe(32)

    response.set_cookie(
        key="access_token",
        value=access_token,
        max_age=settings.access_token_expire_minutes * 60,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
    )

    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
    )

    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    secure = settings.deployment_mode == "production" or (
        settings.deployment_mode == "showcase" and settings.showcase_secure_cookies
    )

    response.delete_cookie(
        "access_token",
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )

    response.delete_cookie(
        "refresh_token",
        path="/api/v1/auth",
        secure=secure,
        httponly=True,
        samesite="lax",
    )

    response.delete_cookie(
        "csrf_token",
        path="/",
        secure=secure,
        httponly=False,
        samesite="lax",
    )

def _check_showcase(expected: bool) -> None:
    if (settings.deployment_mode == "showcase") != expected:
        raise HTTPException(status_code=404, detail="Способ входа недоступен")


@router.get("/showcase", summary="Доступность гостевой демонстрации")
def showcase_status() -> dict[str, bool]:
    return {"enabled": settings.deployment_mode == "showcase"}


@router.post("/showcase/restore", status_code=201)
def restore_guest_registry(current: Annotated[User, Depends(get_current_user)],
                           db: Annotated[Session, Depends(get_db)]) -> dict[str, int]:
    _check_showcase(expected=True)
    with AuditUnitOfWork(db) as work:
        return {"id": seed_register(work, current.id).id}


@router.post("/showcase", status_code=201, summary="Открыть личный учебный реестр")
def showcase_session(
    response: Response,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    _check_showcase(expected=True)

    user_id = open_guest_workspace(db)
    _set_auth_cookies(response, user_id, 0)

    return {"authenticated": True}


@router.post("/token", summary="Авторизация")
def login(
    response: Response,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[Session, Depends(get_db)],
):
    _check_showcase(expected=False)

    email = form.username.strip()
    user = db.query(User).filter(User.email == email).first()

    if user is None and email.lower() != email:
        user = db.query(User).filter(User.email == email.lower()).first()

    if (
        not user
        or not user.is_active
        or "\x00" in form.password
        or not verify_password(form.password, user.hashed_password)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверный email или пароль",
        )

    _set_auth_cookies(response, user.id, user.auth_version)

    return {"authenticated": True}

@router.post("/register", status_code=201, summary="Принять приглашение")
def register(
    body: Registration,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    _check_showcase(expected=False)

    try:
        user_id = register_account(db, body)
    except InvalidInvitation:
        raise HTTPException(
            status_code=400,
            detail="Приглашение недействительно",
        ) from None

    _set_auth_cookies(response, user_id, 0)

    return {"authenticated": True}


@router.post("/refresh", summary="Обновить access-токен")
def refresh(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    _check_showcase(expected=False)

    refresh_token = request.cookies.get("refresh_token")

    if not refresh_token:
        raise HTTPException(status_code=401, detail="Отсутствует refresh-токен")

    try:
        user_id, version = session_claims(refresh_token, "refresh")
    except JWTError:
        raise HTTPException(
            status_code=401,
            detail="Невалидный refresh-токен",
        ) from None

    user = db.get(User, user_id)

    if not user or not user.is_active or user.auth_version != version or guest_expired(user):
        raise HTTPException(status_code=401, detail="Пользователь недоступен")

    _set_auth_cookies(response, user.id, user.auth_version)

    return {"authenticated": True}

@router.get("/me", response_model=CurrentUserRead, summary="Текущий пользователь")
def me(current: Annotated[User, Depends(get_current_user)]):
    return CurrentUserRead.model_validate(current).model_copy(update={"showcase": settings.deployment_mode == "showcase"})

@router.post("/logout", summary="Выход из системы")
def logout(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db)],
):
    refresh_token = request.cookies.get("refresh_token")

    if refresh_token:
        try:
            user_id, version = session_claims(refresh_token, "refresh")
            user = db.get(User, user_id)

            if user and user.auth_version == version:
                # Инвалидируем все сессии пользователя.
                user.auth_version += 1
                db.commit()

        except JWTError:
            pass

    _clear_auth_cookies(response)

    return {"authenticated": False}