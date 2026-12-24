"""Persist human approval checkpoints for durable agent tasks."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261231_agent_task_approvals"
down_revision = "20261230_skill_capability_review"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "agent_task_approvals" not in inspect(bind).get_table_names():
        op.create_table(
            "agent_task_approvals",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("step_key", sa.String(length=120), nullable=False),
            sa.Column("tool_name", sa.String(length=120), nullable=False),
            sa.Column("arguments_json", sa.JSON(), nullable=False),
            sa.Column("summary", sa.String(length=500), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("decided_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("task_id", "step_key", name="uq_agent_task_approval_step"),
        )
    indexes = {index["name"] for index in inspect(bind).get_indexes("agent_task_approvals")}
    for name, column in (
        ("ix_agent_task_approvals_task_id", "task_id"),
        ("ix_agent_task_approvals_workspace_id", "workspace_id"),
        ("ix_agent_task_approvals_status", "status"),
    ):
        if name not in indexes:
            op.create_index(name, "agent_task_approvals", [column])


def downgrade():
    bind = op.get_bind()
    if "agent_task_approvals" in inspect(bind).get_table_names():
        op.drop_table("agent_task_approvals")
