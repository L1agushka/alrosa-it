from sqlalchemy import Column, Integer, String, JSON, UniqueConstraint
from ..core.database import Base


class GroupPolicy(Base):
    """Independent policy for the department name in an inventory file."""
    __tablename__ = "group_policies"
    __table_args__ = (UniqueConstraint("workspace_owner_id", "group_name", name="uq_group_policy_workspace_name"),)

    id = Column(Integer, primary_key=True)
    group_name = Column(String(255), nullable=False)
    workspace_owner_id = Column(Integer, nullable=False, server_default="0")
    settings = Column(JSON, nullable=False)
    rules = Column(JSON, nullable=False)
