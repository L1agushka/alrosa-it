"""
Зависимости авторизации: получение текущего пользователя и проверка роли.
"""
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import get_db
from ..core.security import session_claims
from ..models import User, UserRole



def get_current_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
) -> User:
    token = request.cookies.get("access_token")

    credentials_exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Не удалось проверить токен",
    )

    if not token:
        raise credentials_exc

    try:
        user_id, version = session_claims(token, "access")
    except JWTError:
        raise credentials_exc from None

    user = db.get(User, user_id)

    from ..services.showcase import guest_expired
    if user is None or not user.is_active or user.auth_version != version or guest_expired(user):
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


def require_audit_revision(user: Annotated[User, Depends(get_current_user)]) -> User:
    if settings.deployment_mode == "showcase":
        # Only endpoints that operate on the guest's own workspace use this check.
        return user
    return require_analyst(user)
