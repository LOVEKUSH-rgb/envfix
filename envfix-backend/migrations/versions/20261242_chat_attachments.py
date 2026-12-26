"""Add private workspace chat attachments."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261242_chat_attachments"
down_revision = "20261241_task_dead_letters"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "workspace_chat_attachments" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "workspace_chat_attachments",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("conversation_id", sa.String(36), sa.ForeignKey("workspace_conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("display_name", sa.String(255), nullable=False),
            sa.Column("verified_mime", sa.String(100), nullable=False),
            sa.Column("byte_size", sa.Integer(), nullable=False),
            sa.Column("sha256", sa.String(64), nullable=False),
            sa.Column("extraction_status", sa.String(24), nullable=False),
            sa.Column("extracted_text", sa.Text(), nullable=False, server_default=""),
            sa.Column("content_bytes", sa.LargeBinary(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("workspace_chat_attachments")}
    for name, column in (
        ("ix_workspace_chat_attachments_conversation_id", "conversation_id"),
        ("ix_workspace_chat_attachments_workspace_id", "workspace_id"),
        ("ix_workspace_chat_attachments_owner_user_id", "owner_user_id"),
    ):
        if name not in indexes:
            op.create_index(name, "workspace_chat_attachments", [column])


def downgrade():
    bind = op.get_bind()
    if "workspace_chat_attachments" in set(inspect(bind).get_table_names()):
        op.drop_table("workspace_chat_attachments")
