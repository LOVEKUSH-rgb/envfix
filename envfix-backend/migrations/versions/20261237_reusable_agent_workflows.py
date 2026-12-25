"""Add reusable agent workflow templates and durable run links."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261237_reusable_agent_workflows"
down_revision = "20261236_private_skill_visibility"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "agent_workflows" not in tables:
        op.create_table(
            "agent_workflows",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("description", sa.String(500), nullable=False, server_default=""),
            sa.Column("goal", sa.Text(), nullable=False),
            sa.Column("provider_connection_id", sa.String(36), sa.ForeignKey("provider_connections.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("skill_package_id", sa.String(36), sa.ForeignKey("skill_packages.id", ondelete="SET NULL"), nullable=True),
            sa.Column("model_override", sa.String(120), nullable=True),
            sa.Column("free_only", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("budget_limit_usd", sa.Float(), nullable=True),
            sa.Column("max_steps", sa.Integer(), nullable=False, server_default="25"),
            sa.Column("orchestration_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("memory_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("workspace_id", "name", name="uq_agent_workflow_workspace_name"),
        )
    if "agent_workflow_runs" not in tables:
        op.create_table(
            "agent_workflow_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workflow_id", sa.String(36), sa.ForeignKey("agent_workflows.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="SET NULL"), nullable=True),
            sa.Column("idempotency_key", sa.String(128), nullable=False),
            sa.Column("status", sa.String(24), nullable=False, server_default="submitting"),
            sa.Column("error_summary", sa.String(500), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("workflow_id", "idempotency_key", name="uq_agent_workflow_run_idempotency"),
            sa.UniqueConstraint("task_id", name="uq_agent_workflow_run_task"),
        )
    for table, columns in {
        "agent_workflows": ["workspace_id", "created_by_user_id", "provider_connection_id", "skill_package_id", "enabled"],
        "agent_workflow_runs": ["workflow_id", "workspace_id", "created_by_user_id", "task_id", "status", "created_at"],
    }.items():
        existing = {item["name"] for item in inspect(bind).get_indexes(table)}
        for column in columns:
            name = f"ix_{table}_{column}"
            if name not in existing:
                op.create_index(name, table, [column])


def downgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "agent_workflow_runs" in tables:
        op.drop_table("agent_workflow_runs")
    if "agent_workflows" in tables:
        op.drop_table("agent_workflows")
