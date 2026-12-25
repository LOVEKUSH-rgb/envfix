"""Add authenticated workflow webhook subscriptions and delivery audit."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261239_workflow_webhooks"
down_revision = "20261238_agent_workflow_schedules"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "agent_workflow_webhooks" not in tables:
        op.create_table(
            "agent_workflow_webhooks",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workflow_id", sa.String(36), sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("secret_hash", sa.String(64), nullable=False),
            sa.Column("event_types_json", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("workflow_id", "name", name="uq_workflow_webhook_name"),
        )
        for name, column in (
            ("ix_agent_workflow_webhooks_workflow_id", "workflow_id"),
            ("ix_agent_workflow_webhooks_workspace_id", "workspace_id"),
            ("ix_agent_workflow_webhooks_enabled", "enabled"),
        ):
            op.create_index(name, "agent_workflow_webhooks", [column])
    tables = set(inspect(bind).get_table_names())
    if "agent_workflow_webhook_deliveries" not in tables:
        op.create_table(
            "agent_workflow_webhook_deliveries",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("subscription_id", sa.String(36), sa.ForeignKey("agent_workflow_webhooks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workflow_id", sa.String(36), sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("event_id", sa.String(128), nullable=False),
            sa.Column("event_type", sa.String(120), nullable=False),
            sa.Column("payload_json", sa.JSON(), nullable=False),
            sa.Column("payload_sha256", sa.String(64), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="received"),
            sa.Column("run_id", sa.String(36), sa.ForeignKey("agent_workflow_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("error_summary", sa.String(500), nullable=True),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("subscription_id", "event_id", name="uq_workflow_webhook_delivery_event"),
        )
        for name, column in (
            ("ix_agent_workflow_webhook_deliveries_subscription_id", "subscription_id"),
            ("ix_agent_workflow_webhook_deliveries_workflow_id", "workflow_id"),
            ("ix_agent_workflow_webhook_deliveries_workspace_id", "workspace_id"),
            ("ix_agent_workflow_webhook_deliveries_status", "status"),
            ("ix_agent_workflow_webhook_deliveries_run_id", "run_id"),
            ("ix_agent_workflow_webhook_deliveries_received_at", "received_at"),
        ):
            op.create_index(name, "agent_workflow_webhook_deliveries", [column])


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "agent_workflow_webhook_deliveries" in tables:
        op.drop_table("agent_workflow_webhook_deliveries")
    if "agent_workflow_webhooks" in tables:
        op.drop_table("agent_workflow_webhooks")
