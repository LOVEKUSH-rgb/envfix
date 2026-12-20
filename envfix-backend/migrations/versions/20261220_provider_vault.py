"""Create encrypted workspace model-provider connections."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_provider_vault"
down_revision = "20261220_skill_library"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "provider_connections" not in inspect(bind).get_table_names():
        op.create_table(
            "provider_connections",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("provider", sa.String(length=32), nullable=False),
            sa.Column("label", sa.String(length=80), nullable=False),
            sa.Column("default_model", sa.String(length=120), nullable=False),
            sa.Column("encrypted_api_key", sa.Text(), nullable=False),
            sa.Column("key_hint", sa.String(length=16), nullable=False),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("workspace_id", "provider", "label", name="uq_provider_workspace_provider_label"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("provider_connections")}
    for name, columns in (
        ("ix_provider_connections_workspace_id", ["workspace_id"]),
        ("ix_provider_connections_created_by_user_id", ["created_by_user_id"]),
    ):
        if name not in indexes:
            op.create_index(name, "provider_connections", columns)


def downgrade():
    bind = op.get_bind()
    if "provider_connections" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("provider_connections")}
    for name in ("ix_provider_connections_created_by_user_id", "ix_provider_connections_workspace_id"):
        if name in indexes:
            op.drop_index(name, table_name="provider_connections")
    op.drop_table("provider_connections")
