"""Enforce one active immutable version per workspace skill slug."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261234_skill_active_version"
down_revision = "20261233_task_project_change_link"
branch_labels = None
depends_on = None

INDEX_NAME = "uq_skill_one_active_version_per_workspace_slug"


def upgrade():
    bind = op.get_bind()
    if "skill_packages" not in inspect(bind).get_table_names():
        return

    # Repair any legacy duplicate-active groups deterministically before the
    # unique partial index is created. Keep the newest active package.
    rows = bind.execute(sa.text(
        "SELECT id, workspace_id, slug FROM skill_packages "
        "WHERE enabled = true ORDER BY created_at DESC, id DESC"
    )).mappings().all()
    seen = set()
    for row in rows:
        key = (row["workspace_id"], row["slug"])
        if key in seen:
            bind.execute(
                sa.text(
                    "UPDATE skill_packages SET enabled = false, review_status = 'disabled' "
                    "WHERE id = :skill_id"
                ),
                {"skill_id": row["id"]},
            )
        else:
            seen.add(key)

    indexes = {item["name"] for item in inspect(bind).get_indexes("skill_packages")}
    if INDEX_NAME not in indexes:
        op.create_index(
            INDEX_NAME,
            "skill_packages",
            ["workspace_id", "slug"],
            unique=True,
            sqlite_where=sa.text("enabled = 1"),
            postgresql_where=sa.text("enabled IS TRUE"),
        )


def downgrade():
    bind = op.get_bind()
    if "skill_packages" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("skill_packages")}
    if INDEX_NAME in indexes:
        op.drop_index(INDEX_NAME, table_name="skill_packages")
