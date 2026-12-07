"""Private material revisions and source excerpts for saved answers."""
from alembic import op
import sqlalchemy as sa

revision = "g250_migration_materials"
down_revision = "f240_migration_conditions"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "assistant_materials",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("conversation_id", sa.String(36), sa.ForeignKey("assistant_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("conversation_id", "name", "digest", name="uq_assistant_material_revision"),
    )
    op.add_column("assistant_turns", sa.Column("material_sources", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("assistant_turns", "material_sources")
    op.drop_table("assistant_materials")
