"""Allow private publisher-only skill marketplace listings."""
from alembic import op
from sqlalchemy import inspect

revision = "20261236_private_skill_visibility"
down_revision = "20261235_skill_marketplace"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "skill_publications" not in inspect(bind).get_table_names():
        return
    with op.batch_alter_table("skill_publications") as batch:
        batch.drop_constraint("ck_skill_publication_visibility", type_="check")
        batch.create_check_constraint("ck_skill_publication_visibility", "visibility IN ('private', 'workspace', 'public')")


def downgrade():
    bind = op.get_bind()
    if "skill_publications" not in inspect(bind).get_table_names():
        return
    op.execute("UPDATE skill_publications SET visibility = 'workspace' WHERE visibility = 'private'")
    with op.batch_alter_table("skill_publications") as batch:
        batch.drop_constraint("ck_skill_publication_visibility", type_="check")
        batch.create_check_constraint("ck_skill_publication_visibility", "visibility IN ('workspace', 'public')")
