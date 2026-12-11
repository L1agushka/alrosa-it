"""Compatibility entry point for scripts and v1 integrations."""

from typing import Any
from sqlalchemy.orm import Session

from ..repositories.audit import AuditUnitOfWork
from .audit import AuditService, ImportAudit


def process_audit_file(
    file_bytes: bytes,
    filename: str,
    target_os_name: str,
    db: Session,
    created_by: int | None = None,
) -> dict[str, Any]:
    return (
        AuditService(AuditUnitOfWork(db))
        .import_audit(ImportAudit(file_bytes, filename, target_os_name, created_by))
        .model_dump(mode="json")
    )
