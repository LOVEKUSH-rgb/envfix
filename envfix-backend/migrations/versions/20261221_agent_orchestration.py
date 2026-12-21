"""Add opt-in bounded agent-team orchestration to durable tasks."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261221_agent_orchestration"
down_revision = "20261221_skill_audit"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in inspect(bind).get_columns("agent_tasks")}
    if "orchestration_enabled" not in columns:
        op.add_column(
            "agent_tasks",
            sa.Column("orchestration_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        )


def downgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in inspect(bind).get_columns("agent_tasks")}
    if "orchestration_enabled" in columns:
        op.drop_column("agent_tasks", "orchestration_enabled")
