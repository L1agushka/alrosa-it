"""Private migration conversations and durable, conservatively budgeted turns."""
from datetime import datetime
from sqlalchemy import Boolean, Column, String, Integer, ForeignKey, DateTime, Text, JSON, Numeric, UniqueConstraint, false
from ..core.database import Base


class Conversation(Base):
    __tablename__ = "assistant_conversations"
    id = Column(String(36), primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    audit_session_id = Column(Integer, ForeignKey("audit_sessions.id"), nullable=True)
    title = Column(String(120), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AssistantTurn(Base):
    __tablename__ = "assistant_turns"
    __table_args__ = (UniqueConstraint("conversation_id", "request_id", name="uq_assistant_request"),)
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id = Column(String(36), nullable=False)
    status = Column(String(16), nullable=False)
    prompt = Column(Text, nullable=False)
    response = Column(JSON, nullable=True)
    error_code = Column(String(64), nullable=True)
    usage = Column(JSON, nullable=True)
    reserved_usd = Column(Numeric(12, 8), nullable=False)
    estimated_usd = Column(Numeric(12, 8), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    base_audit_id = Column(Integer, ForeignKey("audit_sessions.id"), nullable=True)
    registry_model = Column(Boolean, nullable=False, server_default=false())
    applied_audit_id = Column(Integer, ForeignKey("audit_sessions.id"), nullable=True)
    material_sources = Column(JSON, nullable=True)
    condition_suggestions = Column(JSON, nullable=True)
    plan_receipt = Column(JSON, nullable=True)


class AssistantBudget(Base):
    __tablename__ = "assistant_budget"
    id = Column(Integer, primary_key=True)
    allocated_usd = Column(Numeric(12, 8), nullable=False, default=0)


class ConditionRevision(Base):
    __tablename__ = "assistant_condition_revisions"
    conversation_id = Column(String(36), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), primary_key=True)
    revision = Column(Integer, primary_key=True)
    audit_id = Column(Integer, ForeignKey("audit_sessions.id", ondelete="SET NULL"))
    conditions = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class AssistantMaterial(Base):
    __tablename__ = "assistant_materials"
    __table_args__ = (UniqueConstraint("conversation_id", "name", "digest", name="uq_assistant_material_revision"),)
    id = Column(String(36), primary_key=True)
    conversation_id = Column(String(36), ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(160), nullable=False)
    digest = Column(String(64), nullable=False)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
