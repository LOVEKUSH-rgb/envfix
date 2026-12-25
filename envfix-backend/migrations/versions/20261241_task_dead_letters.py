"""Add durable dead-letter receipts for terminal agent task failures."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261241_task_dead_letters"
down_revision = "20261240_workflow_graph"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "agent_task_dead_letters" not in set(inspect(bind).get_table_names()):
        op.create_table(
            "agent_task_dead_letters",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("task_id", sa.String(36), sa.ForeignKey("agent_tasks.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("failure_reason", sa.Text(), nullable=False),
            sa.Column("failure_source", sa.String(40), nullable=False),
            sa.Column("attempt_count", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="open"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("task_id", name="uq_agent_task_dead_letter_task"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("agent_task_dead_letters")}
    for name, column in (
        ("ix_agent_task_dead_letters_task_id", "task_id"),
        ("ix_agent_task_dead_letters_workspace_id", "workspace_id"),
        ("ix_agent_task_dead_letters_status", "status"),
        ("ix_agent_task_dead_letters_created_at", "created_at"),
    ):
        if name not in indexes:
            op.create_index(name, "agent_task_dead_letters", [column])


def downgrade():
    bind = op.get_bind()
    if "agent_task_dead_letters" in set(inspect(bind).get_table_names()):
        op.drop_table("agent_task_dead_letters")
