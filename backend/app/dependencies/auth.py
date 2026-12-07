"""
Зависимости авторизации: получение текущего пользователя и проверка роли.
"""
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.security import session_claims
from ..models import User, UserRole


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[Session, Depends(get_db)],
) -> User:
    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Не удалось проверить токен",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id, version = session_claims(token, "access")
    except JWTError:
        raise credentials_exc from None

    user = db.get(User, user_id)
    if user is None or not user.is_active or user.auth_version != version:
        raise credentials_exc
    return user


class RoleChecker:
    """Проверка роли: пускает, если роль входит в allowed."""

    def __init__(self, allowed_roles: list[UserRole]):
        self.allowed_roles = allowed_roles

    def __call__(self, user: Annotated[User, Depends(get_current_user)]) -> User:
        if user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Недостаточно прав. Требуется одна из ролей: "
                       f"{', '.join(r.value for r in self.allowed_roles)}",
            )
        return user


# Готовые чекеры для эндпоинтов
require_viewer = RoleChecker([UserRole.admin, UserRole.analyst, UserRole.viewer])
require_analyst = RoleChecker([UserRole.admin, UserRole.analyst])
require_admin = RoleChecker([UserRole.admin])
