"""Invalidate existing tokens when account access is suspended."""
from alembic import op
import sqlalchemy as sa

revision = "j280_account_access"
down_revision = "i270_registration_invites"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("auth_version", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    op.drop_column("users", "auth_version")
