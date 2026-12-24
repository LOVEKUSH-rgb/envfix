"""Add Ollama token usage counts for unified model usage reporting."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261227_local_usage_counts"
down_revision = "20261226_local_inference_relay"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("local_agent_inference_requests")}
    if "prompt_tokens" not in columns:
        op.add_column("local_agent_inference_requests", sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"))
    if "completion_tokens" not in columns:
        op.add_column("local_agent_inference_requests", sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("local_agent_inference_requests")}
    if "completion_tokens" in columns:
        op.drop_column("local_agent_inference_requests", "completion_tokens")
    if "prompt_tokens" in columns:
        op.drop_column("local_agent_inference_requests", "prompt_tokens")
