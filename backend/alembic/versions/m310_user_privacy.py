"""Enable model-free mode by default for every account."""

import sqlalchemy as sa
from alembic import op

revision = "m310_user_privacy"
down_revision = "l300_access_events"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("llm_privacy_mode", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column("users", "llm_privacy_mode")
