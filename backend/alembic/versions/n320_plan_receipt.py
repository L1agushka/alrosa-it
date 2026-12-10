"""Keep the receipt of a confirmed assistant proposal."""

import sqlalchemy as sa
from alembic import op

revision = "n320_plan_receipt"
down_revision = "m310_user_privacy"
branch_labels = depends_on = None


def upgrade():
    op.add_column("assistant_turns", sa.Column("plan_receipt", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("assistant_turns", "plan_receipt")
