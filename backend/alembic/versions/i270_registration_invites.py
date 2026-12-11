"""Add administrator-issued registration invitations."""
from alembic import op
import sqlalchemy as sa

revision = "i270_registration_invites"
down_revision = "h260_condition_suggestions"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "registration_invites",
        sa.Column("email", sa.String(255), primary_key=True),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("registration_invites")
