"""Add project/skill scopes, expiry and rolling invocation caps to tool grants."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261232_scoped_tool_grants"
down_revision = "20261231_agent_task_approvals"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "workspace_tool_grants" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("workspace_tool_grants")}
    additions = [
        ("project_id", sa.Column("project_id", sa.String(length=36), sa.ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=True)),
        ("skill_package_id", sa.Column("skill_package_id", sa.String(length=36), sa.ForeignKey("skill_packages.id", ondelete="CASCADE"), nullable=True)),
        ("expires_at", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True)),
        ("max_invocations_per_day", sa.Column("max_invocations_per_day", sa.Integer(), nullable=True)),
    ]
    for name, column in additions:
        if name not in existing:
            op.add_column("workspace_tool_grants", column)
    indexes = {item["name"] for item in inspect(bind).get_indexes("workspace_tool_grants")}
    for name, column in (
        ("ix_workspace_tool_grants_project_id", "project_id"),
        ("ix_workspace_tool_grants_skill_package_id", "skill_package_id"),
        ("ix_workspace_tool_grants_expires_at", "expires_at"),
    ):
        if name not in indexes:
            op.create_index(name, "workspace_tool_grants", [column])


def downgrade():
    bind = op.get_bind()
    if "workspace_tool_grants" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("workspace_tool_grants")}
    for name in ("ix_workspace_tool_grants_expires_at", "ix_workspace_tool_grants_skill_package_id", "ix_workspace_tool_grants_project_id"):
        if name in indexes:
            op.drop_index(name, table_name="workspace_tool_grants")
    existing = {column["name"] for column in inspect(bind).get_columns("workspace_tool_grants")}
    for name in ("max_invocations_per_day", "expires_at", "skill_package_id", "project_id"):
        if name in existing:
            op.drop_column("workspace_tool_grants", name)
