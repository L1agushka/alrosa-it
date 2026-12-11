"""Keep the version, rule basis and source of a saved audit."""
from alembic import op
import sqlalchemy as sa

revision = "e230_audit_basis"
down_revision = "d220_assistant_edits"
branch_labels = depends_on = None


def upgrade():
    op.add_column("audit_sessions", sa.Column("rules_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("audit_sessions", sa.Column("rule_basis", sa.JSON()))
    op.add_column("audit_sessions", sa.Column("source_audit_id", sa.Integer()))
    op.create_foreign_key("fk_audit_source", "audit_sessions", "audit_sessions", ["source_audit_id"], ["id"], ondelete="SET NULL")


def downgrade():
    op.drop_constraint("fk_audit_source", "audit_sessions", type_="foreignkey")
    op.drop_column("audit_sessions", "source_audit_id")
    op.drop_column("audit_sessions", "rule_basis")
    op.drop_column("audit_sessions", "rules_version")
