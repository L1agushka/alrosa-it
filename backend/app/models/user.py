from datetime import datetime
from sqlalchemy import false, true, Column, Integer, String, Boolean, ForeignKey, DateTime, Enum
from sqlalchemy.orm import relationship
from ..core.database import Base
from .enums import UserRole


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.viewer)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    llm_privacy_mode = Column(Boolean, nullable=False, server_default=true())
    llm_registry_access = Column(Boolean, nullable=False, server_default=false())
    auth_version = Column(Integer, server_default="0", nullable=False)
    demo_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    department = relationship("Department", back_populates="users")
    audit_sessions = relationship("AuditSession", back_populates="creator")


class RegistrationInvite(Base):
    __tablename__ = "registration_invites"

    email = Column(String(255), primary_key=True)
    token_digest = Column(String(64), nullable=False, unique=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
