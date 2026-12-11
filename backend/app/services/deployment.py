from sqlalchemy import func, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from ..core.config import DEMO_ADMIN_EMAIL, DEMO_ADMIN_PASSWORD, DEMO_DB_PASSWORD, Settings
from ..core.security import verify_password
from ..models import User, UserRole


def validate_production_secrets(config: Settings) -> None:
    if config.deployment_mode == "production" and config.assistant_cloud_public_enabled:
        raise RuntimeError("External model requests are disabled in production")
    if len(config.secret_key.strip().encode("utf-8")) < 32:
        raise RuntimeError("Production requires a randomly generated SECRET_KEY of at least 32 bytes")
    try:
        db_password = make_url(config.database_url).password
    except ArgumentError:
        raise RuntimeError("Production requires a valid DATABASE_URL") from None
    if not db_password or db_password == DEMO_DB_PASSWORD:
        raise RuntimeError("Production requires a dedicated database password")


def active_admin_exists(db: Session) -> bool:
    return db.scalar(select(User.id).where(User.role == UserRole.admin, User.is_active.is_(True)).limit(1)) is not None


def is_demo_account(user: User) -> bool:
    return user.email.lower() == DEMO_ADMIN_EMAIL and verify_password(DEMO_ADMIN_PASSWORD, user.hashed_password)


def verify_production_accounts(db: Session) -> None:
    known_demo_accounts = db.scalars(
        select(User).where(func.lower(User.email) == DEMO_ADMIN_EMAIL, User.is_active.is_(True))
    )
    if any(is_demo_account(user) for user in known_demo_accounts):
        raise RuntimeError("Disable the existing demo account before starting in production mode")
    if not active_admin_exists(db):
        raise RuntimeError("Create an initial administrator with python -m app.bootstrap_admin")
