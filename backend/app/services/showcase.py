from datetime import datetime, timedelta
from functools import lru_cache
from secrets import token_urlsafe

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.security import hash_password
from ..domain.audit import InventoryItem
from ..domain.errors import AuditError
from ..integrations.migration_provider import registry_model_endpoint
from ..models import AuditSession, User, UserRole
from ..models.assistant import Conversation
from ..models.group_policy import GroupPolicy
from ..repositories.audit import AuditUnitOfWork
from .audit import AuditService, ImportAudit


GUEST_DOMAIN = "@guests.example.com"
GUEST_ALLOCATION_LOCK = 374139281
TARGET = "Astra Linux Special Edition 1.7"
PROFILES = (
    ("Офис", 16, 8, 256, ("LibreOffice", "Mozilla Firefox")),
    ("Офис", 2, 4, 120, ("LibreOffice",)),
    ("Бухгалтерия", 8, 4, 256, ("1С:Предприятие 8", "Mozilla Firefox")),
    ("Бухгалтерия", 16, 8, 512, ("Microsoft Office 2021", "КриптоПро CSP")),
    ("Инженеры", 32, 8, 512, ("AutoCAD",)),
    ("Инженеры", 16, 8, 256, ("nanoCAD", "Mozilla Firefox")),
)


@lru_cache(maxsize=1)
def _unusable_password_hash() -> str:
    return hash_password(token_urlsafe(32))


def verify_showcase_database(db: Session) -> None:
    if db.scalar(select(User.id).where(or_(~User.email.endswith(GUEST_DOMAIN), User.role != UserRole.viewer)).limit(1)):
        raise RuntimeError("The showcase requires a separate database without working accounts")
    if settings.assistant_local_model_enabled:
        raise RuntimeError("The showcase uses the existing Terra integration")
    if settings.assistant_cloud_public_enabled and (not registry_model_endpoint() or not settings.assistant_budget_usd):
        raise RuntimeError("Enabling Terra on the showcase requires the Terra key and a positive budget")


def guest_expired(user: User) -> bool:
    return (settings.deployment_mode == "showcase" and user.role == UserRole.viewer
            and user.email.endswith(GUEST_DOMAIN) and user.demo_expires_at is not None
            and user.demo_expires_at <= datetime.utcnow())


def clear_expired(db: Session) -> None:
    # Only accounts with an explicit deadline; never purge pre-existing workspaces.
    if settings.deployment_mode != "showcase":
        return
    ids = list(db.scalars(select(User.id).where(
        User.email.endswith(GUEST_DOMAIN), User.role == UserRole.viewer,
        User.demo_expires_at <= datetime.utcnow()).order_by(User.demo_expires_at).limit(10)
        .with_for_update(skip_locked=True)))
    if ids:
        db.execute(delete(Conversation).where(Conversation.owner_id.in_(ids)))
        db.execute(delete(GroupPolicy).where(GroupPolicy.workspace_owner_id.in_(ids)))
        db.execute(delete(AuditSession).where(AuditSession.created_by.in_(ids)))
        db.execute(delete(User).where(User.id.in_(ids)))


def seed_register(work, user_id):
    items = tuple(
        InventoryItem(f"DEMO-{index:03d}", department, ram, cpu, disk, software, current_os="Windows 10")
        for index, (department, ram, cpu, disk, software) in enumerate(PROFILES * 8, 1)
    )
    return AuditService(work).stage_import(ImportAudit(b"", "Учебный реестр.csv", TARGET, user_id), items)


def open_guest_workspace(db: Session) -> int:
    with AuditUnitOfWork(db) as work:
        db.execute(select(func.pg_advisory_xact_lock(GUEST_ALLOCATION_LOCK)))
        clear_expired(db)
        count = db.scalar(select(func.count()).select_from(User))
        if count >= settings.showcase_guest_limit:
            raise AuditError("showcase_full", "Все места на демонстрации заняты", 429)
        model_available = bool(settings.assistant_budget_usd > 0 and registry_model_endpoint())
        user = User(
            email=f"guest-{token_urlsafe(16).lower()}{GUEST_DOMAIN}", full_name="Гость демонстрации",
            hashed_password=_unusable_password_hash(), role=UserRole.viewer, is_active=True,
            demo_expires_at=datetime.utcnow() + timedelta(days=7),
            llm_privacy_mode=not model_available, llm_registry_access=model_available,
        )
        db.add(user)
        db.flush()
        user_id = user.id
        seed_register(work, user_id)
        return user_id
