"""Create versioned project workspace and approved change requests."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261221_project_workspace"
down_revision = "20261220_tool_gateway"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())

    if "workspace_projects" not in tables:
        op.create_table(
            "workspace_projects",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
    if "workspace_project_files" not in tables:
        op.create_table(
            "workspace_project_files",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("path", sa.String(240), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("sha256_digest", sa.String(64), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("project_id", "path", name="uq_project_file_path"),
        )
    if "workspace_change_requests" not in tables:
        op.create_table(
            "workspace_change_requests",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("requested_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(160), nullable=False),
            sa.Column("reason", sa.String(500), nullable=False),
            sa.Column("changes_json", sa.JSON(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        )
    if "workspace_project_revisions" not in tables:
        op.create_table(
            "workspace_project_revisions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("project_id", sa.String(36), sa.ForeignKey("workspace_projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("file_id", sa.String(36), sa.ForeignKey("workspace_project_files.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version", sa.Integer(), nullable=False),
            sa.Column("path", sa.String(240), nullable=False),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("sha256_digest", sa.String(64), nullable=False),
            sa.Column("change_request_id", sa.String(36), sa.ForeignKey("workspace_change_requests.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    index_map = {
        "workspace_projects": {"ix_workspace_projects_workspace_id": ["workspace_id"], "ix_workspace_projects_created_by_user_id": ["created_by_user_id"]},
        "workspace_project_files": {"ix_workspace_project_files_project_id": ["project_id"]},
        "workspace_change_requests": {"ix_workspace_change_requests_project_id": ["project_id"], "ix_workspace_change_requests_workspace_id": ["workspace_id"], "ix_workspace_change_requests_requested_by_user_id": ["requested_by_user_id"], "ix_workspace_change_requests_status": ["status"]},
        "workspace_project_revisions": {"ix_workspace_project_revisions_project_id": ["project_id"], "ix_workspace_project_revisions_file_id": ["file_id"], "ix_workspace_project_revisions_change_request_id": ["change_request_id"]},
    }
    for table, indexes in index_map.items():
        existing = {item["name"] for item in inspect(bind).get_indexes(table)}
        for name, columns in indexes.items():
            if name not in existing:
                op.create_index(name, table, columns)


def downgrade():
    bind = op.get_bind()
    for table in ("workspace_project_revisions", "workspace_change_requests", "workspace_project_files", "workspace_projects"):
        if table not in inspect(bind).get_table_names():
            continue
        for item in inspect(bind).get_indexes(table):
            op.drop_index(item["name"], table_name=table)
        op.drop_table(table)
