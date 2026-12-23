"""Add explicit workspace memory entries."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261223_workspace_memory"
down_revision = "20261221_model_evaluations"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "workspace_memory_entries" not in inspect(bind).get_table_names():
        op.create_table(
            "workspace_memory_entries",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("category", sa.String(40), nullable=False, server_default="general"),
            sa.Column("tags_json", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("source_type", sa.String(32), nullable=False, server_default="user"),
            sa.Column("source_reference", sa.String(500), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    existing = {item["name"] for item in inspect(bind).get_indexes("workspace_memory_entries")}
    for name, column in (
        ("ix_workspace_memory_entries_workspace_id", "workspace_id"),
        ("ix_workspace_memory_entries_created_by_user_id", "created_by_user_id"),
        ("ix_workspace_memory_entries_category", "category"),
        ("ix_workspace_memory_entries_archived_at", "archived_at"),
    ):
        if name not in existing:
            op.create_index(name, "workspace_memory_entries", [column])


def downgrade():
    bind = op.get_bind()
    if "workspace_memory_entries" in inspect(bind).get_table_names():
        for item in inspect(bind).get_indexes("workspace_memory_entries"):
            op.drop_index(item["name"], table_name="workspace_memory_entries")
        op.drop_table("workspace_memory_entries")
