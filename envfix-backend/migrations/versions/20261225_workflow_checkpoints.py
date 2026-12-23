"""Persist bounded, resumable workflow step checkpoints."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261225_workflow_checkpoints"
down_revision = "20261224_task_memory_retrieval"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "agent_task_checkpoints" not in inspector.get_table_names():
        op.create_table(
            "agent_task_checkpoints",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("task_id", sa.String(length=36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("step_key", sa.String(length=120), nullable=False),
            sa.Column("step_index", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=20), nullable=False, server_default="completed"),
            sa.Column("output_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("output_digest", sa.String(length=64), nullable=False),
            sa.Column("created_by_attempt", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("task_id", "step_key", name="uq_task_checkpoint_step_key"),
        )
    indexes = {index["name"] for index in inspect(bind).get_indexes("agent_task_checkpoints")}
    if "ix_agent_task_checkpoints_task_id" not in indexes:
        op.create_index("ix_agent_task_checkpoints_task_id", "agent_task_checkpoints", ["task_id"])


def downgrade():
    bind = op.get_bind()
    if "agent_task_checkpoints" in inspect(bind).get_table_names():
        indexes = {index["name"] for index in inspect(bind).get_indexes("agent_task_checkpoints")}
        if "ix_agent_task_checkpoints_task_id" in indexes:
            op.drop_index("ix_agent_task_checkpoints_task_id", table_name="agent_task_checkpoints")
        op.drop_table("agent_task_checkpoints")
