"""Persist versioned visual workflow graph definitions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261240_workflow_graph"
down_revision = "20261239_workflow_webhooks"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in inspect(bind).get_columns("agent_workflows")}
    if "graph_json" not in columns:
        op.add_column("agent_workflows", sa.Column("graph_json", sa.JSON(), nullable=True))
    if "graph_revision" not in columns:
        op.add_column("agent_workflows", sa.Column("graph_revision", sa.Integer(), nullable=False, server_default="1"))


def downgrade():
    bind = op.get_bind()
    columns = {item["name"] for item in inspect(bind).get_columns("agent_workflows")}
    if "graph_revision" in columns: op.drop_column("agent_workflows", "graph_revision")
    if "graph_json" in columns: op.drop_column("agent_workflows", "graph_json")
