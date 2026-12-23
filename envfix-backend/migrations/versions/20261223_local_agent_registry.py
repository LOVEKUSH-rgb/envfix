"""Add secure workspace-paired local agent registry."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261223_local_agent_registry"
down_revision = "20261225_workflow_checkpoints"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "local_agent_pairing_codes" not in tables:
        op.create_table(
            "local_agent_pairing_codes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("label", sa.String(length=80), nullable=False),
            sa.Column("code_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_local_agent_pairing_codes_workspace_id", "local_agent_pairing_codes", ["workspace_id"])
    if "local_agents" not in tables:
        op.create_table(
            "local_agents",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(length=80), nullable=False),
            sa.Column("platform", sa.String(length=40), nullable=False),
            sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
            sa.Column("capabilities_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("ollama_reachable", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("local_models_json", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("agent_version", sa.String(length=32), nullable=False, server_default="0.1.0"),
            sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("credential_expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_local_agents_workspace_id", "local_agents", ["workspace_id"])
        op.create_index("ix_local_agents_created_by_user_id", "local_agents", ["created_by_user_id"])


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "local_agents" in tables:
        op.drop_table("local_agents")
    if "local_agent_pairing_codes" in tables:
        op.drop_table("local_agent_pairing_codes")
