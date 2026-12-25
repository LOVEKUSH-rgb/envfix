"""Add bounded recurring schedules for reusable agent workflows."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261238_agent_workflow_schedules"
down_revision = "20261237_reusable_agent_workflows"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "agent_workflow_schedules" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "agent_workflow_schedules",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workflow_id", sa.String(36), sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("interval_minutes", sa.Integer(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("workflow_id", name="uq_agent_workflow_schedule_workflow"),
            sa.CheckConstraint("interval_minutes >= 15 AND interval_minutes <= 43200", name="ck_agent_workflow_schedule_interval"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("agent_workflow_schedules")}
    for name, column in (
        ("ix_agent_workflow_schedules_workflow_id", "workflow_id"),
        ("ix_agent_workflow_schedules_workspace_id", "workspace_id"),
        ("ix_agent_workflow_schedules_enabled", "enabled"),
        ("ix_agent_workflow_schedules_next_run_at", "next_run_at"),
    ):
        if name not in indexes:
            op.create_index(name, "agent_workflow_schedules", [column])


def downgrade():
    if "agent_workflow_schedules" in set(inspect(op.get_bind()).get_table_names()):
        op.drop_table("agent_workflow_schedules")
