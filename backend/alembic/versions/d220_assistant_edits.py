"""Bind prompt edits to an immutable base audit and record their application."""
from alembic import op
import sqlalchemy as sa

revision = "d220_assistant_edits"
down_revision = "c210_assistant"
branch_labels = depends_on = None


def upgrade():
    op.add_column("assistant_turns", sa.Column("base_audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id")))
    op.add_column("assistant_turns", sa.Column("applied_audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id")))


def downgrade():
    op.drop_column("assistant_turns", "applied_audit_id")
    op.drop_column("assistant_turns", "base_audit_id")
