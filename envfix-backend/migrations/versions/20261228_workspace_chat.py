"""Add persistent workspace conversations and messages."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261228_workspace_chat"
down_revision = "20261227_local_usage_counts"
branch_labels = None
depends_on = None


def _ensure_index(bind, table_name, index_name, columns):
    inspector = inspect(bind)
    if inspector.has_table(table_name) and not inspector.has_index(table_name, index_name):
        op.create_index(index_name, table_name, columns)


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("workspace_conversations"):
        op.create_table(
            "workspace_conversations",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(length=120), nullable=False, server_default="New conversation"),
            sa.Column("model_source", sa.String(length=12), nullable=False),
            sa.Column("model", sa.String(length=120), nullable=False),
            sa.Column("connection_id", sa.String(length=36), sa.ForeignKey("provider_connections.id", ondelete="SET NULL"), nullable=True),
            sa.Column("local_agent_id", sa.String(length=36), sa.ForeignKey("local_agents.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    _ensure_index(bind, "workspace_conversations", "ix_workspace_conversations_workspace_id", ["workspace_id"])
    _ensure_index(bind, "workspace_conversations", "ix_workspace_conversations_created_by_user_id", ["created_by_user_id"])
    _ensure_index(bind, "workspace_conversations", "ix_workspace_conversations_updated_at", ["updated_at"])

    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("workspace_conversation_messages"):
        op.create_table(
            "workspace_conversation_messages",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("conversation_id", sa.String(length=36), sa.ForeignKey("workspace_conversations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("sequence", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(length=12), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=True),
            sa.Column("model", sa.String(length=120), nullable=True),
            sa.Column("usage_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("conversation_id", "sequence", name="uq_workspace_chat_message_sequence"),
        )
    _ensure_index(bind, "workspace_conversation_messages", "ix_workspace_conversation_messages_conversation_id", ["conversation_id"])
    _ensure_index(bind, "workspace_conversation_messages", "ix_workspace_conversation_messages_created_at", ["created_at"])


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if inspector.has_table("workspace_conversation_messages"):
        for name in ("ix_workspace_conversation_messages_created_at", "ix_workspace_conversation_messages_conversation_id"):
            if inspect(bind).has_index("workspace_conversation_messages", name):
                op.drop_index(name, table_name="workspace_conversation_messages")
        op.drop_table("workspace_conversation_messages")
    inspector = inspect(bind)
    if inspector.has_table("workspace_conversations"):
        for name in ("ix_workspace_conversations_updated_at", "ix_workspace_conversations_created_by_user_id", "ix_workspace_conversations_workspace_id"):
            if inspect(bind).has_index("workspace_conversations", name):
                op.drop_index(name, table_name="workspace_conversations")
        op.drop_table("workspace_conversations")
