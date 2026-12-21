"""Persist bounded empirical model evaluation runs."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261221_model_evaluations"
down_revision = "20261221_agent_orchestration"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "model_evaluation_runs" not in inspect(bind).get_table_names():
        op.create_table(
            "model_evaluation_runs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", sa.String(24), nullable=False, server_default="running"),
            sa.Column("connection_ids_json", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("suite_json", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("results_json", sa.JSON(), nullable=False, server_default="[]"),
            sa.Column("max_cost_usd", sa.Float(), nullable=False),
            sa.Column("estimated_cost_usd", sa.Float(), nullable=False, server_default="0"),
            sa.Column("actual_estimated_cost_usd", sa.Float(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
    indexes = {
        "ix_model_evaluation_runs_workspace_id": ["workspace_id"],
        "ix_model_evaluation_runs_created_by_user_id": ["created_by_user_id"],
        "ix_model_evaluation_runs_status": ["status"],
        "ix_model_evaluation_runs_created_at": ["created_at"],
    }
    existing = {item["name"] for item in inspect(bind).get_indexes("model_evaluation_runs")}
    for name, columns in indexes.items():
        if name not in existing:
            op.create_index(name, "model_evaluation_runs", columns)


def downgrade():
    bind = op.get_bind()
    if "model_evaluation_runs" not in inspect(bind).get_table_names():
        return
    for item in inspect(bind).get_indexes("model_evaluation_runs"):
        op.drop_index(item["name"], table_name="model_evaluation_runs")
    op.drop_table("model_evaluation_runs")
