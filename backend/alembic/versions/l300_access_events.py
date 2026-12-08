"""Record changes to read grants in the same transaction as the grant."""

import sqlalchemy as sa
from alembic import op

revision = "l300_access_events"
down_revision = "k290_audit_access"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "audit_access_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("recipient_id", sa.Integer(), nullable=False),
        sa.Column("action", sa.String(length=8), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("action IN ('granted', 'revoked')", name="ck_audit_access_event_action"),
    )
    op.create_index("ix_audit_access_events_audit_id", "audit_access_events", ["audit_id"])


def downgrade():
    op.drop_table("audit_access_events")
