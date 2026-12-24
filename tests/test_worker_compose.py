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


def test_local_launcher_normalizes_compose_redis_host():
    launcher = (Path(__file__).resolve().parents[1] / "scripts" / "start-local.ps1").read_text(encoding="utf-8")
    assert "REDIS_URL=redis://cache:6379/0" in launcher
    assert "envfix_local_only|replace-with" in launcher


def test_backend_image_runs_as_unprivileged_user():
    dockerfile = (Path(__file__).resolve().parents[1] / "envfix-backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "adduser --system --ingroup envfix" in dockerfile
    assert "USER envfix" in dockerfile



def test_compose_binds_host_ports_to_loopback_and_requires_database_secret():
    root = Path(__file__).resolve().parents[1]
    compose = yaml.safe_load((root / "envfix-backend" / "docker-compose.yml").read_text(encoding="utf-8"))
    services = compose["services"]
    assert services["api"]["ports"] == ["127.0.0.1:8000:8000"]
    assert services["db"]["ports"] == ["127.0.0.1:5432:5432"]
    assert services["api"]["environment"]["REDIS_URL"] == "${REDIS_URL:-redis://cache:6379/0}"
    assert "POSTGRES_PASSWORD:?" in services["db"]["environment"]["POSTGRES_PASSWORD"]
    assert "POSTGRES_PASSWORD:?" in services["api"]["environment"]["DATABASE_URL"]
    assert "POSTGRES_PASSWORD:?" in services["worker"]["environment"]["DATABASE_URL"]
    example = (root / "envfix-backend" / ".env.example").read_text(encoding="utf-8")
    assert "REDIS_URL=redis://cache:6379/0" in example


def test_local_verifier_checks_worker_process_initialization_not_only_container_state():
    root = Path(__file__).resolve().parents[1]
    verifier = (root / "scripts" / "verify-local.ps1").read_text(encoding="utf-8")

    assert 'docker compose logs --no-color --tail 100 worker' in verifier
    assert 'EnvFix task worker started:' in verifier
    assert 'Durable task worker initialized and entered its polling loop.' in verifier
