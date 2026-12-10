"""Require explicit consent before using registry context in a model call."""

import sqlalchemy as sa
from alembic import op

revision = "o330_registry_access"
down_revision = "n320_plan_receipt"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("llm_registry_access", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("assistant_turns", sa.Column("registry_model", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("assistant_turns", "registry_model")
    op.drop_column("users", "llm_registry_access")
