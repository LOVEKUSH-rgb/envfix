"""Add workspace and public skill marketplace publications."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261235_skill_marketplace"
down_revision = "20261234_skill_active_version"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(inspect(bind).get_table_names())
    if "skill_packages" not in tables or "skill_publications" in tables:
        return
    op.create_table(
        "skill_publications",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("skill_id", sa.String(length=36), sa.ForeignKey("skill_packages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace_id", sa.Integer(), sa.ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("published_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("visibility", sa.String(length=16), nullable=False, server_default="workspace"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="published"),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("visibility IN ('workspace', 'public')", name="ck_skill_publication_visibility"),
        sa.CheckConstraint("status IN ('published', 'withdrawn')", name="ck_skill_publication_status"),
        sa.UniqueConstraint("skill_id", name="uq_skill_publication_skill"),
    )
    op.create_index("ix_skill_publications_skill_id", "skill_publications", ["skill_id"])
    op.create_index("ix_skill_publications_workspace_id", "skill_publications", ["workspace_id"])
    op.create_index("ix_skill_publications_published_by_user_id", "skill_publications", ["published_by_user_id"])
    op.create_index("ix_skill_publications_status", "skill_publications", ["status"])
    op.create_index("ix_skill_publications_visibility_status", "skill_publications", ["visibility", "status"])
    op.create_index("ix_skill_publications_workspace_status", "skill_publications", ["workspace_id", "status"])


def downgrade():
    bind = op.get_bind()
    if "skill_publications" not in inspect(bind).get_table_names():
        return
    op.drop_index("ix_skill_publications_workspace_status", table_name="skill_publications")
    op.drop_index("ix_skill_publications_visibility_status", table_name="skill_publications")
    op.drop_index("ix_skill_publications_status", table_name="skill_publications")
    op.drop_index("ix_skill_publications_published_by_user_id", table_name="skill_publications")
    op.drop_index("ix_skill_publications_workspace_id", table_name="skill_publications")
    op.drop_index("ix_skill_publications_skill_id", table_name="skill_publications")
    op.drop_table("skill_publications")
