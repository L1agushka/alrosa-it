"""Versioned migration conditions owned by a conversation."""
from alembic import op
import sqlalchemy as sa

revision = "f240_migration_conditions"
down_revision = "e230_audit_basis"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "assistant_condition_revisions",
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), primary_key=True),
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id", ondelete="SET NULL")),
        sa.Column("conditions", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("assistant_condition_revisions")
