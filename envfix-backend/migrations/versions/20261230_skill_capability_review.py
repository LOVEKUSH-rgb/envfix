"""Add per-version skill capability approval metadata."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261230_skill_capability_review"
down_revision = "20261229_agent_free_only"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("skill_packages")}
    if "approved_capabilities_json" not in columns:
        op.add_column("skill_packages", sa.Column("approved_capabilities_json", sa.JSON(), nullable=False, server_default="[]"))
    if "capability_review_status" not in columns:
        op.add_column("skill_packages", sa.Column("capability_review_status", sa.String(length=24), nullable=False, server_default="not_requested"))
    if "capability_reviewed_by_user_id" not in columns:
        op.add_column("skill_packages", sa.Column("capability_reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    if "capability_reviewed_at" not in columns:
        op.add_column("skill_packages", sa.Column("capability_reviewed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("skill_packages")}
    for name in ("capability_reviewed_at", "capability_reviewed_by_user_id", "capability_review_status", "approved_capabilities_json"):
        if name in columns:
            op.drop_column("skill_packages", name)
