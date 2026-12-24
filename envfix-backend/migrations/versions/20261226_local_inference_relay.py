"""Add bounded local Ollama inference relay requests."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261226_local_inference_relay"
down_revision = "20261223_local_agent_registry"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "local_agent_inference_requests" not in tables:
        op.create_table(
            "local_agent_inference_requests",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("agent_id", sa.String(length=36), sa.ForeignKey("local_agents.id", ondelete="CASCADE"), nullable=False),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("model", sa.String(length=120), nullable=False),
            sa.Column("prompt", sa.Text(), nullable=False),
            sa.Column("system_prompt", sa.Text(), nullable=False, server_default=""),
            sa.Column("max_output_tokens", sa.Integer(), nullable=False, server_default="1024"),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
            sa.Column("output_text", sa.Text(), nullable=True),
            sa.Column("error_summary", sa.String(length=500), nullable=True),
            sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        for column in ("workspace_id", "agent_id", "requested_by_user_id", "status", "claim_expires_at", "expires_at", "created_at"):
            op.create_index("ix_local_agent_inference_requests_" + column, "local_agent_inference_requests", [column])


def downgrade():
    bind = op.get_bind()
    if "local_agent_inference_requests" in set(inspect(bind).get_table_names()):
        op.drop_table("local_agent_inference_requests")
