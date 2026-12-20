"""Add provider and skill selections to durable tasks."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_task_execution_config"
down_revision = "20261220_model_usage"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in inspect(bind).get_columns("agent_tasks")}
    if "provider_connection_id" not in columns:
        op.add_column(
            "agent_tasks",
            sa.Column("provider_connection_id", sa.String(length=36),
                      sa.ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True),
        )
    if "skill_package_id" not in columns:
        op.add_column(
            "agent_tasks",
            sa.Column("skill_package_id", sa.String(length=36),
                      sa.ForeignKey("skill_packages.id", ondelete="SET NULL"), nullable=True),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("agent_tasks")}
    for name, column in (
        ("ix_agent_tasks_provider_connection_id", "provider_connection_id"),
        ("ix_agent_tasks_skill_package_id", "skill_package_id"),
    ):
        if name not in indexes:
            op.create_index(name, "agent_tasks", [column])


def downgrade():
    bind = op.get_bind()
    if "agent_tasks" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("agent_tasks")}
    for name in ("ix_agent_tasks_skill_package_id", "ix_agent_tasks_provider_connection_id"):
        if name in indexes:
            op.drop_index(name, table_name="agent_tasks")
    columns = {item["name"] for item in inspect(bind).get_columns("agent_tasks")}
    if "skill_package_id" in columns:
        op.drop_column("agent_tasks", "skill_package_id")
    if "provider_connection_id" in columns:
        op.drop_column("agent_tasks", "provider_connection_id")
