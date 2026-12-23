"""Tests for encrypted workspace provider credentials."""
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth_routes  # noqa: E402
from credential_vault import decrypt_provider_secret, encrypt_provider_secret  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    auth_routes._login_failure_buckets.clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client, email):
    response = client.post("/auth/register", json={
        "full_name": "Provider Tester",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": "Provider Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def test_provider_key_is_encrypted_and_never_returned(client):
    account, headers = register(client, "provider-owner@example.com")
    workspace_id = account["workspace"]["id"]
    raw_key = "sk-example-provider-key-not-real-123456"

    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openai",
            "label": "Primary OpenAI",
            "default_model": "gpt-example",
            "api_key": raw_key,
        },
    )
    assert response.status_code == 201, response.text
    connection = response.json()
    assert connection["key_hint"].endswith("3456")
    assert raw_key not in response.text
    assert "encrypted_api_key" not in response.json()

    listed = client.get(f"/api/workspaces/{workspace_id}/providers", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert raw_key not in listed.text

    disabled = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/disable",
        headers=headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["is_enabled"] is False

    enabled = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/enable",
        headers=headers,
    )
    assert enabled.status_code == 200
    assert enabled.json()["is_enabled"] is True

    deleted = client.delete(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}",
        headers=headers,
    )
    assert deleted.status_code == 204



def test_openrouter_provider_connection_is_supported_and_key_is_not_returned(client):
    account, headers = register(client, "provider-openrouter@example.com")
    workspace_id = account["workspace"]["id"]
    raw_key = "sk-or-v1-fake-openrouter-key-123456"
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openrouter",
            "label": "OpenRouter Free",
            "default_model": "openrouter/free",
            "api_key": raw_key,
            "input_cost_per_million_usd": 0,
            "output_cost_per_million_usd": 0,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["provider"] == "openrouter"
    assert response.json()["input_cost_per_million_usd"] == 0
    assert raw_key not in response.text

def test_provider_connection_rejects_unknown_provider(client):
    account, headers = register(client, "provider-invalid@example.com")
    workspace_id = account["workspace"]["id"]
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "unknown",
            "label": "Unknown",
            "default_model": "model",
            "api_key": "long-enough-fake-key",
        },
    )
    assert response.status_code == 422


def test_provider_connections_are_workspace_isolated(client):
    owner, owner_headers = register(client, "provider-owner2@example.com")
    _, outsider_headers = register(client, "provider-outsider@example.com")
    workspace_id = owner["workspace"]["id"]
    created = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=owner_headers,
        json={
            "provider": "groq",
            "label": "Groq",
            "default_model": "llama-example",
            "api_key": "gsk-fake-provider-key-123456",
        },
    )
    assert created.status_code == 201
    response = client.get(
        f"/api/workspaces/{workspace_id}/providers",
        headers=outsider_headers,
    )
    assert response.status_code == 404


def test_credential_vault_round_trip_and_key_rotation_failure(monkeypatch):
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", key)
    encrypted = encrypt_provider_secret("provider-secret-123456")
    assert encrypted != "provider-secret-123456"
    assert decrypt_provider_secret(encrypted) == "provider-secret-123456"

    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    with pytest.raises(RuntimeError, match="could not be decrypted"):
        decrypt_provider_secret(encrypted)


def test_provider_creation_requires_encryption_key(client, monkeypatch):
    account, headers = register(client, "provider-no-key@example.com")
    workspace_id = account["workspace"]["id"]
    monkeypatch.delenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", raising=False)
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "anthropic",
            "label": "Anthropic",
            "default_model": "claude-example",
            "api_key": "fake-anthropic-key-123456",
        },
    )
    assert response.status_code == 503
