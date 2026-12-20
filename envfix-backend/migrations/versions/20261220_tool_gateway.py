"""Add workspace tool grants, approval requests and audit events."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_tool_gateway"
down_revision = "20261220_task_execution_config"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "workspace_tool_grants" not in tables:
        op.create_table(
            "workspace_tool_grants",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("tool_name", sa.String(length=120), nullable=False),
            sa.Column("granted_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("workspace_id", "user_id", "tool_name", name="uq_workspace_tool_grant"),
        )
    if "tool_approvals" not in tables:
        op.create_table(
            "tool_approvals",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("tool_name", sa.String(length=120), nullable=False),
            sa.Column("arguments_json", sa.JSON(), nullable=False),
            sa.Column("reason", sa.String(length=500), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    if "tool_audit_events" not in tables:
        op.create_table(
            "tool_audit_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approval_id", sa.String(length=36), sa.ForeignKey("tool_approvals.id", ondelete="SET NULL"), nullable=True),
            sa.Column("tool_name", sa.String(length=120), nullable=False),
            sa.Column("event_type", sa.String(length=64), nullable=False),
            sa.Column("summary", sa.String(length=500), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    for table, columns in {
        "workspace_tool_grants": {
            "ix_workspace_tool_grants_workspace_id": ["workspace_id"],
            "ix_workspace_tool_grants_user_id": ["user_id"],
            "ix_workspace_tool_grants_tool_name": ["tool_name"],
        },
        "tool_approvals": {
            "ix_tool_approvals_workspace_id": ["workspace_id"],
            "ix_tool_approvals_requested_by_user_id": ["requested_by_user_id"],
            "ix_tool_approvals_tool_name": ["tool_name"],
            "ix_tool_approvals_status": ["status"],
            "ix_tool_approvals_expires_at": ["expires_at"],
            "ix_tool_approvals_created_at": ["created_at"],
        },
        "tool_audit_events": {
            "ix_tool_audit_events_workspace_id": ["workspace_id"],
            "ix_tool_audit_events_actor_user_id": ["actor_user_id"],
            "ix_tool_audit_events_approval_id": ["approval_id"],
            "ix_tool_audit_events_tool_name": ["tool_name"],
            "ix_tool_audit_events_created_at": ["created_at"],
        },
    }.items():
        existing = {item["name"] for item in inspect(bind).get_indexes(table)}
        for name, columns in columns.items():
            if name not in existing:
                op.create_index(name, table, columns)


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    for table in ("tool_audit_events", "tool_approvals", "workspace_tool_grants"):
        if table not in tables:
            continue
        for item in inspect(bind).get_indexes(table):
            op.drop_index(item["name"], table_name=table)
        op.drop_table(table)
