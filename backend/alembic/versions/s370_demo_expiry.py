"""Existing users have no expiry. Only newly created showcase guests opt in."""
from alembic import op
import sqlalchemy as sa

revision = "s370_demo_expiry"
down_revision = "r360_scenarios"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("demo_expires_at", sa.DateTime(), nullable=True))


def downgrade():
    op.drop_column("users", "demo_expires_at")
