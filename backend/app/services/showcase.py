from functools import lru_cache
from secrets import token_urlsafe

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.security import hash_password
from ..domain.audit import InventoryItem
from ..domain.errors import AuditError
from ..integrations.migration_provider import registry_model_endpoint
from ..models import User, UserRole
from ..repositories.audit import AuditUnitOfWork
from .audit import AuditService, ImportAudit


GUEST_DOMAIN = "@guests.example.com"
GUEST_ALLOCATION_LOCK = 374139281
TARGET = "Astra Linux Special Edition 1.7"
GUIDE_NAME = "Учебный регламент.md"
GUIDE_TEXT = """# Проверки перед переходом

Офис. После обновления ОЗУ на DEMO-002 проверьте открытие учебной ведомости в LibreOffice, экспорт в PDF и печать. Запишите результат в план перехода.

Бухгалтерия. Для 1С проверьте запуск, подключение к учебной базе и формирование отчёта. Для КриптоПро CSP проверьте подпись тестового документа.

Инженеры. Для САПР откройте учебный чертёж, проверьте редактирование слоёв и экспорт. Отдельно подтвердите совместимость используемых форматов.
"""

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
