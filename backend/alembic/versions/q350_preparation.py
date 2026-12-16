"""One versioned preparation plan per saved check."""
from alembic import op
import sqlalchemy as sa

revision = "q350_preparation"
down_revision = "p340_private_demo_policies"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "preparation_plans",
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("tasks", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("preparation_plans")
