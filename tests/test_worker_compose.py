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



def test_compose_worker_has_container_resource_and_privilege_limits():
    compose_path = Path(__file__).resolve().parents[1] / "envfix-backend" / "docker-compose.yml"
    worker = yaml.safe_load(compose_path.read_text(encoding="utf-8"))["services"]["worker"]

    assert worker["init"] is True
    assert worker["mem_limit"] == "${ENVFIX_WORKER_CONTAINER_MEMORY:-1536m}"
    assert worker["cpus"] == "${ENVFIX_WORKER_CONTAINER_CPUS:-1.5}"
    assert worker["pids_limit"] == "${ENVFIX_WORKER_CONTAINER_PIDS:-128}"
    assert "ALL" in worker["cap_drop"]
    assert "no-new-privileges:true" in worker["security_opt"]
    assert any(item.startswith("/tmp:") for item in worker["tmpfs"])
