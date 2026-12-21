"""Add append-only audit history for workspace skill lifecycle actions."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261221_skill_audit"
down_revision = "20261221_project_workspace"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "skill_package_audit_events" not in inspect(bind).get_table_names():
        op.create_table(
            "skill_package_audit_events",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("skill_id", sa.String(36), nullable=True),
            sa.Column("actor_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("event_type", sa.String(48), nullable=False),
            sa.Column("summary", sa.String(500), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    indexes = {
        "ix_skill_package_audit_events_workspace_id": ["workspace_id"],
        "ix_skill_package_audit_events_skill_id": ["skill_id"],
        "ix_skill_package_audit_events_actor_user_id": ["actor_user_id"],
        "ix_skill_package_audit_events_event_type": ["event_type"],
        "ix_skill_package_audit_events_created_at": ["created_at"],
    }
    existing = {item["name"] for item in inspect(bind).get_indexes("skill_package_audit_events")}
    for name, columns in indexes.items():
        if name not in existing:
            op.create_index(name, "skill_package_audit_events", columns)


def downgrade():
    bind = op.get_bind()
    if "skill_package_audit_events" not in inspect(bind).get_table_names():
        return
    for item in inspect(bind).get_indexes("skill_package_audit_events"):
        op.drop_index(item["name"], table_name="skill_package_audit_events")
    op.drop_table("skill_package_audit_events")
