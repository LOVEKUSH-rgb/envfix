"""Create the workspace skill package library."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261220_skill_library"
down_revision = "20261220_execution_runtime"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "skill_packages" not in inspect(bind).get_table_names():
        op.create_table(
            "skill_packages",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("slug", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("version", sa.String(length=64), nullable=False),
            sa.Column("source_filename", sa.String(length=255), nullable=False),
            sa.Column("source_type", sa.String(length=20), nullable=False, server_default="upload"),
            sa.Column("source_url", sa.String(length=500), nullable=True),
            sa.Column("sha256_digest", sa.String(length=64), nullable=False),
            sa.Column("manifest_json", sa.JSON(), nullable=False),
            sa.Column("files_json", sa.JSON(), nullable=False),
            sa.Column("risk_flags_json", sa.JSON(), nullable=False),
            sa.Column("review_status", sa.String(length=32), nullable=False, server_default="pending_review"),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("workspace_id", "slug", "version", name="uq_skill_workspace_slug_version"),
        )

    skill_columns = {item["name"] for item in inspect(bind).get_columns("skill_packages")}
    if "source_type" not in skill_columns:
        op.add_column("skill_packages", sa.Column("source_type", sa.String(length=20), nullable=False, server_default="upload"))
    if "source_url" not in skill_columns:
        op.add_column("skill_packages", sa.Column("source_url", sa.String(length=500), nullable=True))

    indexes = {item["name"] for item in inspect(bind).get_indexes("skill_packages")}
    for name, columns in (
        ("ix_skill_packages_workspace_id", ["workspace_id"]),
        ("ix_skill_packages_created_by_user_id", ["created_by_user_id"]),
        ("ix_skill_packages_slug", ["slug"]),
    ):
        if name not in indexes:
            op.create_index(name, "skill_packages", columns)


def downgrade():
    bind = op.get_bind()
    if "skill_packages" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("skill_packages")}
    columns = {item["name"] for item in inspect(bind).get_columns("skill_packages")}
    if "source_url" in columns:
        op.drop_column("skill_packages", "source_url")
    if "source_type" in columns:
        op.drop_column("skill_packages", "source_type")
    for name in (
        "ix_skill_packages_slug",
        "ix_skill_packages_created_by_user_id",
        "ix_skill_packages_workspace_id",
    ):
        if name in indexes:
            op.drop_index(name, table_name="skill_packages")
    op.drop_table("skill_packages")
