"""Tests for persistent workspace chat and tenant/user isolation."""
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
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    auth_routes._login_failure_buckets.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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


def register(client, email, workspace_name):
    response = client.post("/auth/register", json={
        "full_name": "Chat Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": workspace_name,
    })
    assert response.status_code == 201, response.text
    data = response.json()
    return data["workspace"]["id"], {"Authorization": "Bearer " + data["access_token"]}


def create_connection(client, workspace_id, headers):
    response = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider": "openai", "label": "Test OpenAI", "default_model": "test-model",
        "api_key": "sk-fake-model-key-123456789", "input_cost_per_million_usd": 2.0,
        "output_cost_per_million_usd": 8.0,
    })
    assert response.status_code == 201, response.text
    return response.json()


def create_conversation(client, workspace_id, headers):
    connection = create_connection(client, workspace_id, headers)
    response = client.post(f"/api/workspaces/{workspace_id}/chat/conversations", headers=headers, json={
        "model_source": "cloud", "connection_id": connection["id"], "model": "test-model",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_workspace_chat_persists_messages_and_generates_title(client):
    workspace_id, headers = register(client, "chat-owner@example.com", "Chat Space")
    conversation = create_conversation(client, workspace_id, headers)
    conversation_id = conversation["id"]
    user_message = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}/messages",
        headers=headers, json={"role": "user", "content": "Help me design the API"},
    )
    assert user_message.status_code == 201
    assistant_message = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}/messages",
        headers=headers, json={"role": "assistant", "content": "Start with resource boundaries.", "provider": "openai",
                               "usage": {"total_tokens": 18, "estimated_cost_usd": 0.001, "ignored": "secret"}},
    )
    assert assistant_message.status_code == 201
    detail = client.get(f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}", headers=headers)
    assert detail.status_code == 200
    data = detail.json()
    assert data["title"] == "Help me design the API"
    assert [item["role"] for item in data["messages"]] == ["user", "assistant"]
    assert [item["sequence"] for item in data["messages"]] == [1, 2]
    assert data["messages"][1]["usage"] == {"total_tokens": 18, "estimated_cost_usd": 0.001}


def test_chat_conversation_is_private_to_creator_and_workspace(client):
    workspace_id, owner_headers = register(client, "chat-private-owner@example.com", "Private Space")
    _, outsider_headers = register(client, "chat-private-outsider@example.com", "Other Space")
    conversation = create_conversation(client, workspace_id, owner_headers)
    conversation_id = conversation["id"]
    assert client.get(f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}", headers=outsider_headers).status_code == 404
    assert client.get(f"/api/workspaces/{workspace_id}/chat/conversations", headers=outsider_headers).status_code == 404


def test_chat_rejects_mismatched_model_source(client):
    workspace_id, headers = register(client, "chat-invalid@example.com", "Invalid Space")
    response = client.post(f"/api/workspaces/{workspace_id}/chat/conversations", headers=headers, json={
        "model_source": "local", "connection_id": "11111111-1111-4111-8111-111111111111",
        "model": "llama3",
    })
    assert response.status_code == 422


def test_chat_message_rejects_blank_content(client):
    workspace_id, headers = register(client, "chat-blank@example.com", "Blank Space")
    conversation = create_conversation(client, workspace_id, headers)
    response = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}/messages",
        headers=headers, json={"role": "user", "content": "   "},
    )
    assert response.status_code == 422


def test_conversation_can_be_renamed_and_other_users_cannot_rename_it(client):
    workspace_id, owner_headers = register(client, "chat-rename-owner@example.com", "Rename Space")
    _, outsider_headers = register(client, "chat-rename-outsider@example.com", "Other Space")
    conversation = create_conversation(client, workspace_id, owner_headers)
    url = f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}"
    renamed = client.patch(url, headers=owner_headers, json={"title": "  API design notes  "})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "API design notes"
    assert client.patch(url, headers=owner_headers, json={"title": "  "}).status_code == 422
    assert client.patch(url, headers=outsider_headers, json={"title": "Private title"}).status_code == 404
