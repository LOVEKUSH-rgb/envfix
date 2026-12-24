"""Persist free-only policy and selected model for durable agent tasks."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261229_agent_free_only"
down_revision = "20261228_workspace_chat"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("agent_tasks")}
    if "free_only" not in columns:
        op.add_column("agent_tasks", sa.Column("free_only", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "model_override" not in columns:
        op.add_column("agent_tasks", sa.Column("model_override", sa.String(length=120), nullable=True))


def downgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("agent_tasks")}
    if "model_override" in columns:
        op.drop_column("agent_tasks", "model_override")
    if "free_only" in columns:
        op.drop_column("agent_tasks", "free_only")
