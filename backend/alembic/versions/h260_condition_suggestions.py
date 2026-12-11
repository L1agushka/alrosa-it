"""Retain verified form-to-plan mappings alongside saved responses."""
from alembic import op
import sqlalchemy as sa

revision = "h260_condition_suggestions"
down_revision = "g250_migration_materials"
branch_labels = depends_on = None


def upgrade():
    op.add_column("assistant_turns", sa.Column("condition_suggestions", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("assistant_turns", "condition_suggestions")
