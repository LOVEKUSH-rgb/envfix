"""Add workspace subscription fields for optional Stripe billing."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from database import Base  # noqa: E402
import models  # noqa: F401,E402

revision = "20261220_billing"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Bootstrap existing application tables on a new database; create_all is additive.
    Base.metadata.create_all(bind=op.get_bind())
    inspector = inspect(op.get_bind())
    columns = {column["name"] for column in inspector.get_columns("organizations")}
    additions = [
        sa.Column("plan", sa.String(length=20), nullable=False, server_default="free"),
        sa.Column("subscription_status", sa.String(length=30), nullable=False, server_default="inactive"),
        sa.Column("stripe_customer_id", sa.String(length=255), nullable=True),
        sa.Column("stripe_subscription_id", sa.String(length=255), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
    ]
    for column in additions:
        if column.name not in columns:
            op.add_column("organizations", column)
    team_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("teams")}
    if "api_key_hash" not in team_columns:
        op.add_column("teams", sa.Column("api_key_hash", sa.String(length=64), nullable=True))
    user_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("users")}
    if "email_verified" not in user_columns:
        op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    user_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("users")}
    if "auth_version" not in user_columns:
        op.add_column("users", sa.Column("auth_version", sa.Integer(), nullable=False, server_default="0"))
    team_indexes = {index["name"] for index in inspect(op.get_bind()).get_indexes("teams")}
    if "ix_teams_api_key_hash" not in team_indexes:
        op.create_index("ix_teams_api_key_hash", "teams", ["api_key_hash"], unique=True)
    indexes = {index["name"] for index in inspect(op.get_bind()).get_indexes("organizations")}
    for name, column in (
        ("ix_organizations_stripe_customer_id", "stripe_customer_id"),
        ("ix_organizations_stripe_subscription_id", "stripe_subscription_id"),
    ):
        if name not in indexes:
            op.create_index(name, "organizations", [column], unique=True)


def downgrade():
    inspector = inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    for table in ("email_action_tokens", "organization_invitations", "stripe_webhook_events"):
        if table in tables:
            op.drop_table(table)
    indexes = {index["name"] for index in inspector.get_indexes("organizations")}
    team_indexes = {index["name"] for index in inspect(op.get_bind()).get_indexes("teams")}
    if "ix_teams_api_key_hash" in team_indexes:
        op.drop_index("ix_teams_api_key_hash", table_name="teams")
    for name in ("ix_organizations_stripe_customer_id", "ix_organizations_stripe_subscription_id"):
        if name in indexes:
            op.drop_index(name, table_name="organizations")
    columns = {column["name"] for column in inspect(op.get_bind()).get_columns("organizations")}
    team_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("teams")}
    if "api_key_hash" in team_columns:
        op.drop_column("teams", "api_key_hash")
    user_columns = {column["name"] for column in inspect(op.get_bind()).get_columns("users")}
    if "auth_version" in user_columns:
        op.drop_column("users", "auth_version")
    if "email_verified" in user_columns:
        op.drop_column("users", "email_verified")
    for name in ("current_period_end", "stripe_subscription_id", "stripe_customer_id",
                 "subscription_status", "plan"):
        if name in columns:
            op.drop_column("organizations", name)
