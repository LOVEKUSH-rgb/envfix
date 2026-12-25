"""Migration coverage for the single-active-skill-version invariant."""
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "envfix-backend"
    / "migrations"
    / "versions"
    / "20261234_skill_active_version.py"
)


def load_migration():
    spec = importlib.util.spec_from_file_location("skill_active_version_migration", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_migration_repairs_legacy_duplicates_and_enforces_unique_active_version():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE skill_packages (
                id VARCHAR(36) PRIMARY KEY,
                workspace_id INTEGER NOT NULL,
                slug VARCHAR(64) NOT NULL,
                enabled BOOLEAN NOT NULL,
                review_status VARCHAR(32) NOT NULL,
                created_at DATETIME NOT NULL
            )
        """))
        connection.execute(text("""
            INSERT INTO skill_packages (id, workspace_id, slug, enabled, review_status, created_at)
            VALUES
                ('older', 1, 'research-helper', 1, 'acknowledged_untrusted', '2026-12-24 10:00:00'),
                ('newer', 1, 'research-helper', 1, 'acknowledged_untrusted', '2026-12-25 10:00:00'),
                ('other-workspace', 2, 'research-helper', 1, 'acknowledged_untrusted', '2026-12-25 11:00:00')
        """))

        migration = load_migration()
        operations = Operations(MigrationContext.configure(connection))
        original_op = migration.op
        migration.op = operations
        try:
            migration.upgrade()
            # Re-running the migration body is safe and does not create a
            # duplicate index or change the selected active version.
            migration.upgrade()
        finally:
            migration.op = original_op

        rows = connection.execute(text(
            "SELECT id, enabled FROM skill_packages ORDER BY id"
        )).all()
        enabled = {row.id for row in rows if row.enabled}
        assert enabled == {"newer", "other-workspace"}
        indexes = {item["name"] for item in inspect(connection).get_indexes("skill_packages")}
        assert "uq_skill_one_active_version_per_workspace_slug" in indexes

        with pytest.raises(IntegrityError):
            with connection.begin_nested():
                connection.execute(text("""
                    INSERT INTO skill_packages
                    (id, workspace_id, slug, enabled, review_status, created_at)
                    VALUES ('duplicate', 1, 'research-helper', 1, 'acknowledged_untrusted', '2026-12-26 10:00:00')
                """))
    engine.dispose()
