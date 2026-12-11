"""Add revocable read access to individual saved audits."""
import sqlalchemy as sa
from alembic import op

revision = "k290_audit_access"
down_revision = "j280_account_access"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "audit_read_grants",
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("granted_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_audit_read_grants_user_id", "audit_read_grants", ["user_id"])


def downgrade():
    op.drop_table("audit_read_grants")
