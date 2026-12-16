from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, JSON, ForeignKey, func
from sqlalchemy.orm import relationship
from ..core.database import Base


class AuditSession(Base):
    __tablename__ = "audit_sessions"

    id = Column(Integer, primary_key=True)
    filename = Column(String(255), nullable=False)
    target_os_id = Column(Integer, ForeignKey("operating_systems.id"), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    summary = Column(JSON, nullable=True)
    rules_version = Column(Integer, nullable=False, server_default="1")
    rule_basis = Column(JSON, nullable=True)
    source_audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="SET NULL"), nullable=True)

    target_os = relationship("OperatingSystem", back_populates="sessions")
    department = relationship("Department", back_populates="sessions")
    creator = relationship("User", back_populates="audit_sessions")
    workstations = relationship(
        "Workstation",
        back_populates="audit_session",
        cascade="all, delete-orphan",
    )

    @property
    def target_os_name(self):
        return self.target_os.name


class AuditReadGrant(Base):
    __tablename__ = "audit_read_grants"

    audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    granted_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    granted_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class AuditAccessEvent(Base):
    __tablename__ = "audit_access_events"

    id = Column(Integer, primary_key=True)
    audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, nullable=False)
    recipient_id = Column(Integer, nullable=False)
    action = Column(String(8), nullable=False)
    occurred_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class PreparationPlan(Base):
    __tablename__ = "preparation_plans"

    audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(Integer, nullable=False)
    tasks = Column(JSON, nullable=False)


class ScenarioShelf(Base):
    __tablename__ = "scenario_shelves"

    audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True)
    entries = Column(JSON, nullable=False)
