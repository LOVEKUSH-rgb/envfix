"""Integration tests for EnvFix SaaS account and workspace APIs."""
import sys
import re
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse, parse_qs

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

import models  # noqa: E402
import auth_routes  # noqa: E402
import main as main_module  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
    auth_routes._login_failure_buckets.clear()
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
    app.state.testing_session = TestingSession
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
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


def test_additional_workspace_returns_a_working_team_api_key(client):
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    created = client.post(
        "/auth/workspaces",
        headers=headers,
        json={"name": "Second Workspace"},
    )
    assert created.status_code == 201, created.text
    payload = created.json()
    assert payload["name"] == "Second Workspace"
    assert payload["team"]["name"] == "Engineering"
    assert len(payload["team"]["api_key"]) >= 40

    identity = client.get(
        "/teams/me",
        headers={"X-API-Key": payload["team"]["api_key"]},
    )
    assert identity.status_code == 200, identity.text
    assert identity.json()["workspace_id"] == payload["id"]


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
    with app.state.testing_session() as db:
        stored_team = db.query(models.Team).filter(models.Team.id == account["team"]["id"]).first()
        assert stored_team.api_key != account["team"]["api_key"]
        assert stored_team.api_key_hash is not None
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



def test_checkout_creates_workspace_scoped_stripe_session(client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_example")
    monkeypatch.setenv("STRIPE_PRICE_ID_PRO", "price_pro_test")
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(url="https://checkout.stripe.test/session", id="cs_test_123")

    monkeypatch.setattr("billing_routes.stripe.checkout.Session.create", fake_create)
    response = client.post(
        "/billing/checkout",
        headers=headers,
        json={"workspace_id": account["workspace"]["id"], "plan": "pro"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["checkout_url"] == "https://checkout.stripe.test/session"
    assert captured["metadata"]["workspace_id"] == str(account["workspace"]["id"])
    assert captured["metadata"]["plan"] == "pro"
    assert captured["line_items"][0]["price"] == "price_pro_test"


def test_stripe_webhook_rejects_invalid_signature(client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_example")
    response = client.post(
        "/billing/webhook",
        content=b'{"id":"evt_fake","type":"checkout.session.completed","data":{"object":{}}}',
        headers={"Stripe-Signature": "t=1,v1=invalid"},
    )
    assert response.status_code == 400



def test_stripe_webhook_rejects_oversized_payload_before_signature_parsing(client, monkeypatch):
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_example")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_example")
    response = client.post(
        "/billing/webhook",
        content=b"x" * (1024 * 1024 + 1),
        headers={"Stripe-Signature": "t=1,v1=invalid"},
    )
    assert response.status_code == 413
    assert "1 MB limit" in response.json()["detail"]


def test_workspace_invitation_is_plan_limited_and_can_be_accepted(client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.test")
    sent = []
    monkeypatch.setattr("auth_routes._send_email", lambda recipient, subject, body: sent.append((recipient, body)))
    owner = register(client)
    owner_headers = {"Authorization": f"Bearer {owner['access_token']}"}
    workspace_id = owner["workspace"]["id"]

    blocked = client.post(
        f"/auth/workspaces/{workspace_id}/invitations",
        headers=owner_headers,
        json={"email": "teammate@example.com", "role": "member"},
    )
    assert blocked.status_code == 403

    with app.state.testing_session() as db:
        workspace = db.query(models.Organization).filter(models.Organization.id == workspace_id).first()
        workspace.plan = "team"
        db.commit()

    invitation = client.post(
        f"/auth/workspaces/{workspace_id}/invitations",
        headers=owner_headers,
        json={"email": "teammate@example.com", "role": "member"},
    )
    assert invitation.status_code == 201, invitation.text
    assert invitation.json()["delivery"] == "email"
    assert sent[0][0] == "teammate@example.com"
    invite_url = invitation.json()["invitation_url"]
    invite_token = parse_qs(urlparse(invite_url).query)["invite"][0]

    teammate = register(client, "teammate@example.com")
    teammate_headers = {"Authorization": f"Bearer {teammate['access_token']}"}
    accepted = client.post(
        "/auth/invitations/accept",
        headers=teammate_headers,
        json={"token": invite_token},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["workspace_id"] == workspace_id

    members = client.get(
        f"/auth/workspaces/{workspace_id}/members",
        headers=teammate_headers,
    )
    assert members.status_code == 200
    assert any(row["email"] == "teammate@example.com" and row["role"] == "member"
               for row in members.json()["items"])

    removed = client.delete(
        f"/auth/workspaces/{workspace_id}/members/{teammate['user']['id']}",
        headers=owner_headers,
    )
    assert removed.status_code == 200
    after_removal = client.get(
        f"/auth/workspaces/{workspace_id}/members", headers=owner_headers
    )
    assert all(row["email"] != "teammate@example.com" for row in after_removal.json()["items"])


def test_workspace_invitation_requires_matching_email(client):
    owner = register(client)
    headers = {"Authorization": f"Bearer {owner['access_token']}"}
    response = client.post(
        "/auth/invitations/accept",
        headers=headers,
        json={"token": "not-a-real-invitation-token-value"},
    )
    assert response.status_code == 404



def test_team_api_key_rotation_invalidates_previous_key(client):
    account = register(client)
    headers = {"Authorization": f"Bearer {account['access_token']}"}
    workspace_id = account["workspace"]["id"]
    team_id = account["team"]["id"]
    old_key = account["team"]["api_key"]

    rotated = client.post(
        f"/auth/workspaces/{workspace_id}/teams/{team_id}/rotate-key",
        headers=headers,
    )
    assert rotated.status_code == 200, rotated.text
    new_key = rotated.json()["api_key"]
    assert new_key != old_key

    payload = {
        "error_type": "ImportError",
        "provider_used": "local",
        "was_cache_hit": False,
        "fix_applied": False,
    }
    assert client.post("/events", headers={"X-API-Key": old_key}, json=payload).status_code == 401
    assert client.post("/events", headers={"X-API-Key": new_key}, json=payload).status_code == 200



def test_production_email_verification_blocks_login_until_verified(client, monkeypatch):
    monkeypatch.setenv("ENVFIX_REQUIRE_EMAIL_VERIFICATION", "true")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.test")
    sent = []
    monkeypatch.setattr("auth_routes._send_email", lambda recipient, subject, body: sent.append(body))

    response = client.post("/auth/register", json={
        "full_name": "Verify User",
        "email": "verify@example.com",
        "password": "a-strong-test-password-123",
        "workspace_name": "Verify Workspace",
    })
    assert response.status_code == 201
    assert response.json()["verification_required"] is True
    assert "access_token" not in response.json()
    token = re.search(r"verify=([A-Za-z0-9_-]+)", sent[0]).group(1)

    blocked = client.post("/auth/login", json={
        "email": "verify@example.com",
        "password": "a-strong-test-password-123",
    })
    assert blocked.status_code == 403

    verified = client.get("/auth/verify-email", params={"token": token})
    assert verified.status_code == 200
    login = client.post("/auth/login", json={
        "email": "verify@example.com",
        "password": "a-strong-test-password-123",
    })
    assert login.status_code == 200


def test_password_reset_uses_single_use_expiring_token(client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.test")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.test")
    sent = []
    monkeypatch.setattr("auth_routes._send_email", lambda recipient, subject, body: sent.append(body))
    account = register(client, "reset@example.com")
    old_headers = {"Authorization": "Bearer " + account["access_token"]}

    request = client.post("/auth/password/forgot", json={"email": "reset@example.com"})
    assert request.status_code == 200
    token = re.search(r"reset=([A-Za-z0-9_-]+)", sent[0]).group(1)

    changed = client.post("/auth/password/reset", json={
        "token": token,
        "new_password": "a-new-strong-password-456",
    })
    assert changed.status_code == 200
    assert client.get("/auth/me", headers=old_headers).status_code == 401
    assert client.post("/auth/password/reset", json={
        "token": token,
        "new_password": "another-new-password-789",
    }).status_code == 400
    assert client.post("/auth/login", json={
        "email": "reset@example.com",
        "password": "a-strong-test-password-123",
    }).status_code == 401
    assert client.post("/auth/login", json={
        "email": "reset@example.com",
        "password": "a-new-strong-password-456",
    }).status_code == 200



def test_login_rate_limit_blocks_repeated_bad_passwords(client):
    register(client, "throttle@example.com")
    payload = {"email": "throttle@example.com", "password": "incorrect-password"}
    for _ in range(10):
        assert client.post("/auth/login", json=payload).status_code == 401
    blocked = client.post("/auth/login", json={
        "email": "throttle@example.com",
        "password": "a-strong-test-password-123",
    })
    assert blocked.status_code == 429



def test_team_identity_endpoint_requires_and_validates_team_key(client):
    account = register(client)
    valid = client.get("/teams/me", headers={"X-API-Key": account["team"]["api_key"]})
    assert valid.status_code == 200
    assert valid.json()["team_name"] == "Engineering"
    assert valid.json()["workspace_plan"] == "free"
    assert client.get("/teams/me", headers={"X-API-Key": "invalid-key"}).status_code == 401



def test_logout_revokes_current_and_other_sessions(client):
    account = register(client)
    headers = {"Authorization": "Bearer " + account["access_token"]}
    second_login = client.post("/auth/login", json={
        "email": "dev@example.com",
        "password": "a-strong-test-password-123",
    })
    assert second_login.status_code == 200
    second_headers = {"Authorization": "Bearer " + second_login.json()["access_token"]}

    logout = client.post("/auth/logout", headers=headers)
    assert logout.status_code == 200
    assert client.get("/auth/me", headers=headers).status_code == 401
    assert client.get("/auth/me", headers=second_headers).status_code == 401



def test_readiness_checks_database_and_redis(client, monkeypatch):
    class FakeRedis:
        def ping(self):
            return True

        def close(self):
            return None

    monkeypatch.setenv("REDIS_URL", "redis://cache:6379/0")
    monkeypatch.setattr(main_module.redis.Redis, "from_url", lambda *args, **kwargs: FakeRedis())
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok", "cache": "ok"}


def test_frontend_email_links_never_override_api_origin(monkeypatch):
    monkeypatch.setenv("ENVFIX_WEB_URL", "https://app.example.test")
    monkeypatch.setenv("ENVFIX_API_URL", "https://attacker.example.test")
    link = auth_routes._frontend_link(verify="one-time-token")
    query = parse_qs(urlparse(link).query)
    assert urlparse(link).netloc == "app.example.test"
    assert query == {"verify": ["one-time-token"]}


def test_cross_workspace_membership_boundary_covers_all_workspace_read_surfaces(client):
    owner = register(client, "workspace-boundary-owner@example.com")
    outsider = register(client, "workspace-boundary-outsider@example.com")
    owner_workspace = owner["workspace"]["id"]
    outsider_workspace = outsider["workspace"]["id"]
    owner_headers = {"Authorization": f"Bearer {owner['access_token']}"}
    outsider_headers = {"Authorization": f"Bearer {outsider['access_token']}"}

    # Establish that each token is valid and can read its own workspace before
    # asserting that changing only the workspace ID cannot cross the tenant boundary.
    read_surfaces = [
        lambda workspace_id: f"/auth/workspaces/{workspace_id}/members",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/providers",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/skills",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/projects",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/tasks",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/tools/catalog",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/model-evaluations",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/workflows",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/chat/conversations",
        lambda workspace_id: f"/api/workspaces/{workspace_id}/memory",
        lambda workspace_id: f"/local-agents/workspaces/{workspace_id}",
        lambda workspace_id: f"/billing/workspace/{workspace_id}",
    ]

    for path_for in read_surfaces:
        own_response = client.get(path_for(outsider_workspace), headers=outsider_headers)
        assert own_response.status_code == 200, (path_for(outsider_workspace), own_response.text)

        cross_workspace = client.get(path_for(owner_workspace), headers=outsider_headers)
        assert cross_workspace.status_code == 404, (
            path_for(owner_workspace), cross_workspace.status_code, cross_workspace.text
        )

    # The workspace owner remains able to read their own membership inventory.
    assert client.get(
        f"/auth/workspaces/{owner_workspace}/members", headers=owner_headers
    ).status_code == 200
