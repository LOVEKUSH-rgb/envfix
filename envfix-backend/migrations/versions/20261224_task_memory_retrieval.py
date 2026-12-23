"""Add controlled workspace-memory retrieval settings to durable tasks."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261224_task_memory_retrieval"
down_revision = "20261223_workspace_memory"
branch_labels = None
depends_on = None


def upgrade():
    # The bootstrap migration calls Base.metadata.create_all(), which can
    # create columns from the current model before this revision runs.
    # Keep this migration safe for both fresh and previously-created databases.
    bind = op.get_bind()
    existing = {column["name"] for column in inspect(bind).get_columns("agent_tasks")}
    additions = (
        sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("memory_limit", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("memory_query", sa.String(length=500), nullable=True),
        sa.Column("memory_categories_json", sa.JSON(), nullable=False, server_default="[]"),
    )
    for column in additions:
        if column.name not in existing:
            op.add_column("agent_tasks", column)


def downgrade():
    bind = op.get_bind()
    existing = {column["name"] for column in inspect(bind).get_columns("agent_tasks")}
    for name in ("memory_categories_json", "memory_query", "memory_limit", "memory_enabled"):
        if name in existing:
            op.drop_column("agent_tasks", name)
