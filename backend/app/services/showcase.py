from functools import lru_cache
from secrets import token_urlsafe

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.security import hash_password
from ..domain.audit import InventoryItem
from ..domain.errors import AuditError
from ..models import User, UserRole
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
    if settings.assistant_budget_usd or settings.assistant_local_model_enabled or settings.assistant_cloud_aggregate_enabled:
        raise RuntimeError("The showcase uses offline assistance only")


def open_guest_workspace(db: Session) -> int:
    with AuditUnitOfWork(db) as work:
        db.execute(select(func.pg_advisory_xact_lock(GUEST_ALLOCATION_LOCK)))
        count = db.scalar(select(func.count()).select_from(User))
        if count >= settings.showcase_guest_limit:
            raise AuditError("showcase_full", "Все места на демонстрации заняты", 429)
        user = User(
            email=f"guest-{token_urlsafe(16).lower()}{GUEST_DOMAIN}", full_name="Гость демонстрации",
            hashed_password=_unusable_password_hash(), role=UserRole.viewer, is_active=True,
        )
        db.add(user)
        db.flush()
        user_id = user.id
        items = tuple(
            InventoryItem(f"DEMO-{index:03d}", department, ram, cpu, disk, software, current_os="Windows 10")
            for index, (department, ram, cpu, disk, software) in enumerate(PROFILES * 8, 1)
        )
        AuditService(work).stage_import(ImportAudit(b"", "Учебный реестр.csv", TARGET, user_id), items)
        return user_id
