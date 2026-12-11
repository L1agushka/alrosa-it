from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import User, UserRole
from .deployment import is_demo_account


class AccessChangeError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def update_account_access(
    db: Session,
    actor: User,
    target_id: int,
    *,
    role: UserRole | None = None,
    is_active: bool | None = None,
) -> User:
    if target_id == actor.id and (role not in (None, UserRole.admin) or is_active is False):
        raise AccessChangeError(409, "Свою учётную запись нельзя заблокировать или лишить роли администратора")

    actor_id, actor_version = actor.id, actor.auth_version
    accounts = {
        user.id: user for user in db.scalars(
            select(User).where(User.id.in_((actor_id, target_id)))
            .order_by(User.id).with_for_update().execution_options(populate_existing=True)
        )
    }
    current = accounts.get(actor_id)
    if not current or not current.is_active or current.role != UserRole.admin or current.auth_version != actor_version:
        raise AccessChangeError(403, "Доступ к управлению пользователями отозван")
    target = accounts.get(target_id)
    if not target:
        raise AccessChangeError(404, "Пользователь не найден")
    if is_active is True and settings.deployment_mode == "production" and is_demo_account(target):
        raise AccessChangeError(409, "Демонстрационная учётная запись недоступна в рабочем режиме")

    if role is not None:
        target.role = role
    if is_active is not None and is_active != target.is_active:
        target.is_active = is_active
        if not is_active:
            target.auth_version += 1
    db.commit()
    db.refresh(target)
    return target
