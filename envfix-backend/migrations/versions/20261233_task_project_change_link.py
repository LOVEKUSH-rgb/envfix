"""Link agent-staged project changes to their originating durable task."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261233_task_project_change_link"
down_revision = "20261232_scoped_tool_grants"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "workspace_change_requests" not in inspect(bind).get_table_names():
        return
    columns = {column["name"] for column in inspect(bind).get_columns("workspace_change_requests")}
    if "task_id" not in columns:
        op.add_column("workspace_change_requests", sa.Column("task_id", sa.String(length=36), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True))
    indexes = {item["name"] for item in inspect(bind).get_indexes("workspace_change_requests")}
    if "ix_workspace_change_requests_task_id" not in indexes:
        op.create_index("ix_workspace_change_requests_task_id", "workspace_change_requests", ["task_id"])


def downgrade():
    bind = op.get_bind()
    if "workspace_change_requests" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("workspace_change_requests")}
    if "ix_workspace_change_requests_task_id" in indexes:
        op.drop_index("ix_workspace_change_requests_task_id", table_name="workspace_change_requests")
    columns = {column["name"] for column in inspect(bind).get_columns("workspace_change_requests")}
    if "task_id" in columns:
        op.drop_column("workspace_change_requests", "task_id")
