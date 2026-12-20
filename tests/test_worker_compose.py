"""Deployment contract tests for the separately supervised task worker."""
from pathlib import Path

import yaml


def test_compose_defines_worker_with_shared_database_and_credential_key():
    compose_path = Path(__file__).resolve().parents[1] / "envfix-backend" / "docker-compose.yml"
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))

    services = compose["services"]
    assert {"api", "db", "cache", "worker"} <= set(services)

    api_env = services["api"]["environment"]
    worker = services["worker"]
    worker_env = worker["environment"]

    assert worker["command"] == ["python", "-m", "execution_worker"]
    assert worker_env["DATABASE_URL"] == api_env["DATABASE_URL"]
    assert worker_env["ENVFIX_CREDENTIAL_ENCRYPTION_KEY"] == api_env["ENVFIX_CREDENTIAL_ENCRYPTION_KEY"]
    assert worker["depends_on"]["api"]["condition"] == "service_healthy"
    assert worker["restart"] == "unless-stopped"
