"""Integration tests for EnvFix SaaS account and workspace APIs."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client, email="dev@example.com"):
    response = client.post("/auth/register", json={
        "full_name": "Test Developer",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": "Test Workspace",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_registration_login_and_authenticated_overview(client):
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "dev@example.com"

    overview = client.get("/auth/overview", headers=headers)
    assert overview.status_code == 200
    assert overview.json()["totals"]["teams"] == 1
    assert overview.json()["workspaces"][0]["name"] == "Test Workspace"

    login = client.post("/auth/login", json={
        "email": "DEV@example.com",
        "password": "a-strong-test-password-123",
    })
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"


def test_workspace_team_creation_is_scoped_to_membership(client):
    account = register(client)
    workspace_id = account["workspace"]["id"]
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    created = client.post(
        f"/auth/workspaces/{workspace_id}/teams",
        headers=headers,
        json={"name": "Frontend"},
    )
    assert created.status_code == 201, created.text
    assert created.json()["name"] == "Frontend"
    assert len(created.json()["api_key"]) >= 40

    other_account = register(client, "other@example.com")
    other_headers = {"Authorization": f"Bearer {other_account['access_token']}"}
    denied = client.post(
        f"/auth/workspaces/{workspace_id}/teams",
        headers=other_headers,
        json={"name": "Unauthorized"},
    )
    assert denied.status_code == 404


def test_health_probe_is_available(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_protected_account_routes_require_authentication(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/overview").status_code == 401



def test_billing_requires_authentication(client):
    assert client.get("/billing/workspace/1").status_code == 401
    assert client.post("/billing/checkout", json={"workspace_id": 1, "plan": "pro"}).status_code == 401


def test_billing_status_and_disabled_checkout(client, monkeypatch):
    monkeypatch.delenv("STRIPE_SECRET_KEY", raising=False)
    monkeypatch.delenv("STRIPE_WEBHOOK_SECRET", raising=False)
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    workspace_id = account["workspace"]["id"]

    status_response = client.get(f"/billing/workspace/{workspace_id}", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["plan"] == "free"
    assert status_response.json()["billing_configured"] is False

    checkout = client.post(
        "/billing/checkout",
        headers=headers,
        json={"workspace_id": workspace_id, "plan": "pro"},
    )
    assert checkout.status_code == 503


def test_billing_rejects_unknown_plan(client):
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    response = client.post(
        "/billing/checkout",
        headers=headers,
        json={"workspace_id": account["workspace"]["id"], "plan": "enterprise"},
    )
    assert response.status_code == 422



def test_free_workspace_monthly_event_quota(client):
    account = register(client)
    headers = {"X-API-Key": account["team"]["api_key"]}
    payload = {
        "error_type": "ModuleNotFoundError",
        "provider_used": "local",
        "was_cache_hit": False,
        "fix_applied": False,
    }
    for _ in range(100):
        response = client.post("/events", headers=headers, json=payload)
        assert response.status_code == 200, response.text
    limited = client.post("/events", headers=headers, json=payload)
    assert limited.status_code == 429
    assert "Monthly free event limit" in limited.json()["detail"]
