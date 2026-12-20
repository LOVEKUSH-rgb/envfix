"""Create per-request model token usage records."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_model_usage"
down_revision = "20261220_provider_vault"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "model_usage" not in inspect(bind).get_table_names():
        op.create_table(
            "model_usage",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("provider_connection_id", sa.String(length=36), sa.ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("model", sa.String(length=120), nullable=False),
            sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("estimated_cost_usd", sa.Float(), nullable=True),
            sa.Column("request_id", sa.String(length=36), nullable=False, unique=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("model_usage")}
    for name, columns in (
        ("ix_model_usage_workspace_id", ["workspace_id"]),
        ("ix_model_usage_created_by_user_id", ["created_by_user_id"]),
        ("ix_model_usage_provider_connection_id", ["provider_connection_id"]),
        ("ix_model_usage_created_at", ["created_at"]),
    ):
        if name not in indexes:
            op.create_index(name, "model_usage", columns)


def downgrade():
    bind = op.get_bind()
    if "model_usage" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("model_usage")}
    for name in (
        "ix_model_usage_created_at",
        "ix_model_usage_provider_connection_id",
        "ix_model_usage_created_by_user_id",
        "ix_model_usage_workspace_id",
    ):
        if name in indexes:
            op.drop_index(name, table_name="model_usage")
    op.drop_table("model_usage")
