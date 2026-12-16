"""Keep the last five scenario inputs per audit, without copying inventory."""
from alembic import op
import sqlalchemy as sa

revision = "r360_scenarios"
down_revision = "q350_preparation"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "scenario_shelves",
        sa.Column("audit_id", sa.Integer(), sa.ForeignKey("audit_sessions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("entries", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("scenario_shelves")
