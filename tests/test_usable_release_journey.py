"""Cross-feature acceptance journey for the first usable EnvFix release.

Exercises the authenticated workspace path used by envfix-web:
register -> connect provider -> generate -> persist chat -> install skill ->
create project -> queue a skill-backed task -> inspect task history.
External provider traffic is mocked; API authorization and persistence are real.
"""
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
import model_gateway  # noqa: E402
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


def test_first_usable_workspace_journey(client, monkeypatch):
    registered = client.post("/auth/register", json={
        "full_name": "Release Journey Tester",
        "email": "usable-journey@example.com",
        "password": "a-strong-test-password-123",
        "workspace_name": "Usable Journey Workspace",
    })
    assert registered.status_code == 201, registered.text
    account = registered.json()
    workspace_id = account["workspace"]["id"]
    headers = {"Authorization": f"Bearer {account['access_token']}"}

    connected = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider": "openai", "label": "Acceptance OpenAI",
        "default_model": "acceptance-model",
        "api_key": "sk-acceptance-test-key-123456",
        "input_cost_per_million_usd": 1.0,
        "output_cost_per_million_usd": 2.0,
    })
    assert connected.status_code == 201, connected.text
    connection = connected.json()
    assert "api_key" not in connection

    async def fake_provider_call(provider, api_key, model, prompt, max_output_tokens, temperature, system_prompt=None):
        assert provider == "openai"
        assert api_key == "sk-acceptance-test-key-123456"
        assert model == "acceptance-model"
        assert "Explain a Python import error" in prompt
        return "Check the active interpreter and install the missing package.", 24, 14

    monkeypatch.setattr(model_gateway, "_call_provider", fake_provider_call)
    generated = client.post(f"/api/workspaces/{workspace_id}/models/generate", headers=headers, json={
        "connection_id": connection["id"], "model": "acceptance-model",
        "prompt": "Explain a Python import error", "max_output_tokens": 128,
        "preflight_cost_limit_usd": 0.01,
    })
    assert generated.status_code == 200, generated.text
    generation = generated.json()
    assert generation["content"].startswith("Check the active interpreter")
    assert generation["usage"]["total_tokens"] == 38

    usage = client.get(f"/api/workspaces/{workspace_id}/models/usage", headers=headers)
    assert usage.status_code == 200, usage.text
    assert usage.json()["total_tokens"] == 38

    created_chat = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations", headers=headers,
        json={"title": "Python import troubleshooting", "model_source": "cloud",
              "connection_id": connection["id"], "model": "acceptance-model"},
    )
    assert created_chat.status_code == 201, created_chat.text
    conversation_id = created_chat.json()["id"]
    for message in (
        {"role": "user", "content": "Explain a Python import error"},
        {"role": "assistant", "content": generation["content"], "provider": generation["provider"],
         "model": generation["model"], "usage": generation["usage"]},
    ):
        response = client.post(
            f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}/messages",
            headers=headers, json=message,
        )
        assert response.status_code == 201, response.text
    detail = client.get(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}", headers=headers,
    )
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2

    catalog = client.get("/api/skills/catalog?q=python")
    assert catalog.status_code == 200
    python_skill = next(item for item in catalog.json() if item["slug"] == "python-debugger")
    installed = client.post(
        f"/api/workspaces/{workspace_id}/skills/install/{python_skill['slug']}", headers=headers,
    )
    assert installed.status_code == 201, installed.text
    skill = installed.json()
    assert skill["enabled"] is False
    enabled = client.post(
        f"/api/workspaces/{workspace_id}/skills/{skill['id']}/enable",
        headers=headers, json={"acknowledge_untrusted": True},
    )
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["enabled"] is True

    project_response = client.post(
        f"/api/workspaces/{workspace_id}/projects", headers=headers,
        json={"name": "Import Error Demo", "description": "Acceptance journey project"},
    )
    assert project_response.status_code == 201, project_response.text
    project_id = project_response.json()["id"]

    task_response = client.post(
        f"/api/workspaces/{workspace_id}/tasks", headers=headers,
        json={
            "title": "Investigate Python import error",
            "goal": "Inspect the project context and explain how to resolve the missing import.",
            "context": {"project_id": project_id, "conversation_id": conversation_id},
            "provider_connection_id": connection["id"], "model": "acceptance-model",
            "skill_package_id": skill["id"], "max_steps": 5,
        },
    )
    assert task_response.status_code == 201, task_response.text
    task = task_response.json()
    assert task["status"] == "queued"
    assert task["provider_connection_id"] == connection["id"]
    assert task["skill_package_id"] == skill["id"]

    task_detail = client.get(f"/api/workspaces/{workspace_id}/tasks/{task['id']}", headers=headers)
    assert task_detail.status_code == 200, task_detail.text
    assert task_detail.json()["status"] == "queued"
    events = client.get(f"/api/workspaces/{workspace_id}/tasks/{task['id']}/events", headers=headers)
    assert events.status_code == 200, events.text
    assert any(item["event_type"] == "task.created" for item in events.json())
