from logging.config import fileConfig
import os
import sys
from pathlib import Path

from alembic import context
from sqlalchemy import Column, MetaData, String, Table, engine_from_config, inspect, pool, text

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from database import Base  # noqa: E402
import models  # noqa: F401,E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
database_url = os.getenv("DATABASE_URL")
if database_url:
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
target_metadata = Base.metadata


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True,
                      dialect_opts={"paramstyle": "named"}, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def _ensure_version_table_capacity(connection):
    """Allow long revision identifiers on databases with bounded VARCHAR columns.

    Alembic's default version_num is VARCHAR(32). EnvFix revision identifiers
    can exceed that length, and SQLite does not enforce VARCHAR lengths, which
    previously hid a PostgreSQL-only migration failure.
    """
    version_table = Table(
        "alembic_version",
        MetaData(),
        Column("version_num", String(128), nullable=False, primary_key=True),
    )
    version_table.create(connection, checkfirst=True)

    if connection.dialect.name == "postgresql":
        columns = inspect(connection).get_columns("alembic_version")
        version_column = next((column for column in columns if column["name"] == "version_num"), None)
        current_length = getattr(version_column["type"], "length", None) if version_column else None
        if current_length is not None and current_length < 128:
            connection.execute(text(
                "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)"
            ))


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.", poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        with connection.begin():
            _ensure_version_table_capacity(connection)
        context.configure(connection=connection, target_metadata=target_metadata,
                          compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
