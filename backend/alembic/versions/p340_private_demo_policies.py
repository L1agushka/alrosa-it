"""Keep showcase group policies isolated by guest."""

from alembic import op
import sqlalchemy as sa

revision = "p340_private_demo_policies"
down_revision = "o330_registry_access"
branch_labels = depends_on = None


def upgrade():
    op.add_column("group_policies", sa.Column("workspace_owner_id", sa.Integer(), server_default="0", nullable=False))
    op.drop_index("ix_group_policies_group_name", table_name="group_policies")
    op.create_unique_constraint("uq_group_policy_workspace_name", "group_policies", ["workspace_owner_id", "group_name"])


def downgrade():
    op.execute("DELETE FROM group_policies WHERE workspace_owner_id <> 0")
    op.drop_constraint("uq_group_policy_workspace_name", "group_policies", type_="unique")
    op.create_index("ix_group_policies_group_name", "group_policies", ["group_name"], unique=True)
    op.drop_column("group_policies", "workspace_owner_id")
