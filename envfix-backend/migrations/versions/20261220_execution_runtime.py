"""Add durable, workspace-scoped agent tasks and task event history.

The preceding bootstrap migration uses Base.metadata.create_all(). On a fresh
database that may already create these new model tables, so this migration is
intentionally safe when either table exists.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_execution_runtime"
down_revision = "20261220_billing"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    if "agent_tasks" not in tables:
        op.create_table(
            "agent_tasks",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("title", sa.String(length=160), nullable=False),
            sa.Column("goal", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="queued"),
            sa.Column("context_json", sa.JSON(), nullable=False),
            sa.Column("budget_limit_usd", sa.Float(), nullable=True),
            sa.Column("max_steps", sa.Integer(), nullable=False, server_default="25"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("result_json", sa.JSON(), nullable=True),
            sa.Column("error_summary", sa.Text(), nullable=True),
            sa.Column("idempotency_key", sa.String(length=128), nullable=True),
            sa.Column("worker_id", sa.String(length=128), nullable=True),
            sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.UniqueConstraint("workspace_id", "idempotency_key", name="uq_agent_task_workspace_idempotency"),
        )

    # Add newly introduced lease/retry columns when upgrading a database
    # where the task table was created by an earlier application revision.
    task_columns = {item["name"] for item in inspect(bind).get_columns("agent_tasks")}
    task_additions = (
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("worker_id", sa.String(length=128), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
    )
    for column in task_additions:
        if column.name not in task_columns:
            op.add_column("agent_tasks", column)

    inspector = inspect(bind)
    task_indexes = {item["name"] for item in inspector.get_indexes("agent_tasks")}
    for name, columns in (
        ("ix_agent_tasks_workspace_id", ["workspace_id"]),
        ("ix_agent_tasks_created_by_user_id", ["created_by_user_id"]),
        ("ix_agent_tasks_status", ["status"]),
        ("ix_agent_tasks_created_at", ["created_at"]),
        ("ix_agent_tasks_worker_id", ["worker_id"]),
        ("ix_agent_tasks_lease_expires_at", ["lease_expires_at"]),
        ("ix_agent_tasks_next_attempt_at", ["next_attempt_at"]),
    ):
        if name not in task_indexes:
            op.create_index(name, "agent_tasks", columns)

    tables = set(inspect(bind).get_table_names())
    if "agent_task_events" not in tables:
        op.create_table(
            "agent_task_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("event_type", sa.String(length=64), nullable=False),
            sa.Column("message", sa.String(length=500), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    event_indexes = {item["name"] for item in inspect(bind).get_indexes("agent_task_events")}
    for name, columns in (
        ("ix_agent_task_events_task_id", ["task_id"]),
        ("ix_agent_task_events_created_at", ["created_at"]),
    ):
        if name not in event_indexes:
            op.create_index(name, "agent_task_events", columns)


def downgrade():
    inspector = inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "agent_task_events" in tables:
        indexes = {item["name"] for item in inspector.get_indexes("agent_task_events")}
        for name in ("ix_agent_task_events_created_at", "ix_agent_task_events_task_id"):
            if name in indexes:
                op.drop_index(name, table_name="agent_task_events")
        op.drop_table("agent_task_events")

    inspector = inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "agent_tasks" in tables:
        indexes = {item["name"] for item in inspector.get_indexes("agent_tasks")}
        for name in (
            "ix_agent_tasks_created_at",
            "ix_agent_tasks_next_attempt_at",
            "ix_agent_tasks_lease_expires_at",
            "ix_agent_tasks_worker_id",
            "ix_agent_tasks_status",
            "ix_agent_tasks_created_by_user_id",
            "ix_agent_tasks_workspace_id",
        ):
            if name in indexes:
                op.drop_index(name, table_name="agent_tasks")
        op.drop_table("agent_tasks")
