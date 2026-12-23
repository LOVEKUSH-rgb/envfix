"""Add controlled workspace-memory retrieval settings to durable tasks."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_task_memory_retrieval"
down_revision = "20261223_workspace_memory"
branch_labels = None
depends_on = None


def upgrade():
    # SQLite supports ADD COLUMN directly. Avoid batch table recreation:
    # agent_tasks has legacy constraints that trigger circular ordering in Alembic.
    op.add_column("agent_tasks", sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("agent_tasks", sa.Column("memory_limit", sa.Integer(), nullable=False, server_default="8"))
    op.add_column("agent_tasks", sa.Column("memory_query", sa.String(length=500), nullable=True))
    op.add_column("agent_tasks", sa.Column("memory_categories_json", sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    op.drop_column("agent_tasks", "memory_categories_json")
    op.drop_column("agent_tasks", "memory_query")
    op.drop_column("agent_tasks", "memory_limit")
    op.drop_column("agent_tasks", "memory_enabled")
