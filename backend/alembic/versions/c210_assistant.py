"""Private assistant conversations and durable request budget."""
from alembic import op
import sqlalchemy as sa

revision = "c210_assistant"
down_revision = "a120_group_policies"
branch_labels = depends_on = None


def upgrade():
    op.create_table("assistant_conversations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("audit_session_id", sa.Integer(), sa.ForeignKey("audit_sessions.id")),
        sa.Column("title", sa.String(120), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_index("ix_assistant_conversations_owner_id", "assistant_conversations", ["owner_id"])
    op.create_table("assistant_turns",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("response", sa.JSON()), sa.Column("error_code", sa.String(64)),
        sa.Column("usage", sa.JSON()), sa.Column("reserved_usd", sa.Numeric(12,8), nullable=False),
        sa.Column("estimated_usd", sa.Numeric(12,8)), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("conversation_id", "request_id", name="uq_assistant_request"))
    op.create_index("ix_assistant_turns_conversation_id", "assistant_turns", ["conversation_id"])
    op.create_table("assistant_budget", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("allocated_usd", sa.Numeric(12,8), nullable=False))


def downgrade():
    op.drop_table("assistant_turns")
    op.drop_table("assistant_conversations")
    op.drop_table("assistant_budget")
