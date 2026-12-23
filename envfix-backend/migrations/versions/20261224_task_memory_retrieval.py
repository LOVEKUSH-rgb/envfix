"""Add controlled workspace-memory retrieval settings to durable tasks."""
from alembic import op
import sqlalchemy as sa

revision = "20261224_task_memory_retrieval"
down_revision = "20261223_workspace_memory"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("agent_tasks") as batch:
        batch.add_column(sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column("memory_limit", sa.Integer(), nullable=False, server_default="8"))
        batch.add_column(sa.Column("memory_query", sa.String(length=500), nullable=True))
        batch.add_column(sa.Column("memory_categories_json", sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    with op.batch_alter_table("agent_tasks") as batch:
        batch.drop_column("memory_categories_json")
        batch.drop_column("memory_query")
        batch.drop_column("memory_limit")
        batch.drop_column("memory_enabled")
