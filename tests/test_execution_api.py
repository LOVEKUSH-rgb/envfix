"""Tests for the workspace-scoped durable task registry."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

import auth_routes  # noqa: E402
import execution_routes  # noqa: E402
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
        "full_name": "Task Tester",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": "Task Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def create_payload(title="Prepare research", goal="Prepare a sourced research brief about AI agents"):
    return {
        "title": title,
        "goal": goal,
        "context": {"project": "platform-research", "source_count": 12},
        "budget_limit_usd": None,
        "max_steps": 15,
    }


def test_task_create_detail_and_event_history(client):
    account, headers = register(client, "owner@example.com")
    workspace_id = account["workspace"]["id"]
    created = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(),
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "queued"
    assert task["workspace_id"] == workspace_id
    assert task["orchestration_enabled"] is False
    assert task["events"][0]["event_type"] == "task.created"

    detail = client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["goal"] == create_payload()["goal"]
    assert len(detail.json()["events"]) == 1

    listed = client.get(f"/api/workspaces/{workspace_id}/tasks", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [task["id"]]


def test_task_creation_is_idempotent_within_workspace(client):
    account, headers = register(client, "idempotent@example.com")
    workspace_id = account["workspace"]["id"]
    headers = {**headers, "Idempotency-Key": "research-brief-001"}
    first = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(),
    )
    second = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(title="A changed title"),
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert second.json()["id"] == first.json()["id"]
    assert second.json()["title"] == "Prepare research"


def test_task_workspace_isolation(client):
    owner, owner_headers = register(client, "task-owner@example.com")
    _, outsider_headers = register(client, "task-outsider@example.com")
    workspace_id = owner["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=owner_headers,
        json=create_payload(),
    ).json()

    assert client.get(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=outsider_headers,
    ).status_code == 404
    assert client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}",
        headers=outsider_headers,
    ).status_code == 404
    assert client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=outsider_headers,
        json=create_payload(),
    ).status_code == 404


def test_queued_task_can_be_cancelled_and_records_event(client):
    account, headers = register(client, "cancel@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(),
    ).json()
    cancelled = client.post(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/cancel",
        headers=headers,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert [event["event_type"] for event in cancelled.json()["events"]] == [
        "task.created", "task.cancelled"
    ]


def test_task_endpoints_require_authentication(client):
    assert client.get("/api/workspaces/1/tasks").status_code == 401



def test_task_rejects_blank_text_and_oversized_context(client):
    account, headers = register(client, "validation@example.com")
    workspace_id = account["workspace"]["id"]

    blank = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(title="   "),
    )
    assert blank.status_code == 422

    oversized = create_payload()
    oversized["context"] = {"large": "x" * 33000}
    response = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=oversized,
    )
    assert response.status_code == 422


def test_task_event_history_supports_bounded_cursor_pagination(client):
    account, headers = register(client, "event-pages@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(),
    ).json()
    first = client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/events?limit=1",
        headers=headers,
    )
    assert first.status_code == 200
    assert len(first.json()) == 1
    first_id = first.json()[0]["id"]
    second = client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/events?after_id={first_id}&limit=1",
        headers=headers,
    )
    assert second.status_code == 200
    assert second.json() == []
    assert client.get(
        f"/api/workspaces/{workspace_id}/tasks/not-a-task/events",
        headers=headers,
    ).status_code == 404


def test_task_can_opt_into_multi_agent_orchestration(client):
    account, headers = register(client, "orchestration-api@example.com")
    workspace_id = account["workspace"]["id"]
    payload = create_payload()
    payload["orchestration_enabled"] = True
    created = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=payload,
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["orchestration_enabled"] is True
    assert task["events"][0]["payload"]["orchestration_enabled"] is True
    detail = client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["orchestration_enabled"] is True


def test_free_only_agent_task_persists_verified_model_and_allows_zero_price_budget(client, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    account, headers = register(client, "free-agent-task@example.com")
    workspace_id = account["workspace"]["id"]
    provider = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openrouter", "label": "OpenRouter free",
            "default_model": "openrouter/free", "api_key": "sk-or-fake-agent-key-123456",
            "input_cost_per_million_usd": 9.0, "output_cost_per_million_usd": 19.0,
        },
    )
    assert provider.status_code == 201, provider.text

    async def verify(model_id):
        return model_id == "openrouter/free"
    monkeypatch.setattr(execution_routes, "is_currently_free_openrouter_model", verify)

    payload = create_payload()
    payload.update({
        "provider_connection_id": provider.json()["id"],
        "model": "openrouter/free",
        "free_only": True,
        "budget_limit_usd": 0.01,
    })
    created = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["free_only"] is True
    assert task["model_override"] == "openrouter/free"
    assert task["provider_connection_id"] == provider.json()["id"]
    assert task["events"][0]["payload"]["free_only"] is True
    assert task["events"][0]["payload"]["model"] == "openrouter/free"


def test_free_only_agent_task_rejects_paid_provider_model_and_auto_routing(client, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    account, headers = register(client, "free-agent-reject@example.com")
    workspace_id = account["workspace"]["id"]

    openai = client.post(
        f"/api/workspaces/{workspace_id}/providers", headers=headers,
        json={"provider":"openai","label":"OpenAI","default_model":"gpt-test",
              "api_key":"sk-fake-agent-key-123456"},
    )
    assert openai.status_code == 201, openai.text
    payload = create_payload()
    payload.update({"provider_connection_id":openai.json()["id"],"free_only":True})
    rejected = client.post(f"/api/workspaces/{workspace_id}/tasks",headers=headers,json=payload)
    assert rejected.status_code == 400
    assert "no paid fallback" in rejected.json()["detail"]

    openrouter = client.post(
        f"/api/workspaces/{workspace_id}/providers", headers=headers,
        json={"provider":"openrouter","label":"OpenRouter","default_model":"vendor/paid-model",
              "api_key":"sk-or-fake-agent-key-123456"},
    )
    assert openrouter.status_code == 201, openrouter.text
    async def verify(_model_id):
        return False
    monkeypatch.setattr(execution_routes, "is_currently_free_openrouter_model", verify)
    payload.update({"provider_connection_id":openrouter.json()["id"],"model":"vendor/paid-model"})
    rejected_model = client.post(f"/api/workspaces/{workspace_id}/tasks",headers=headers,json=payload)
    assert rejected_model.status_code == 400
    assert "currently verified" in rejected_model.json()["detail"]

    payload.update({"auto_route":True,"provider_connection_id":None})
    rejected_auto = client.post(f"/api/workspaces/{workspace_id}/tasks",headers=headers,json=payload)
    assert rejected_auto.status_code == 400
    assert "automatic routing" in rejected_auto.json()["detail"]


def test_task_auto_routes_to_lowest_configured_cost_provider(client, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    account, headers = register(client, "auto-route@example.com")
    workspace_id = account["workspace"]["id"]

    def add_provider(provider, label, input_rate, output_rate):
        response = client.post(
            f"/api/workspaces/{workspace_id}/providers",
            headers=headers,
            json={
                "provider": provider,
                "label": label,
                "default_model": f"{provider}-model",
                "api_key": "sk-fake-auto-route-key-123456",
                "input_cost_per_million_usd": input_rate,
                "output_cost_per_million_usd": output_rate,
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    add_provider("openai", "Expensive", 10, 30)
    affordable = add_provider("groq", "Affordable", 0.2, 0.5)
    payload = create_payload()
    payload["auto_route"] = True
    payload["budget_limit_usd"] = 0.01
    created = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=payload,
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["provider_connection_id"] == affordable["id"]
    routing = task["events"][0]["payload"]["routing"]
    assert routing["strategy"] == "cost_optimized"
    assert routing["provider"] == "groq"
    assert routing["estimated_cost_usd"] < 0.01
    assert "actual usage is measured" in routing["estimate_note"]


def test_task_auto_route_requires_priced_connection(client, monkeypatch):
    from cryptography.fernet import Fernet
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    account, headers = register(client, "auto-route-unpriced@example.com")
    workspace_id = account["workspace"]["id"]
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openai",
            "label": "Unpriced",
            "default_model": "unknown-model",
            "api_key": "sk-fake-auto-route-key-123456",
        },
    )
    assert response.status_code == 201, response.text
    payload = create_payload()
    payload["auto_route"] = True
    rejected = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=payload,
    )
    assert rejected.status_code == 400
    assert "configured input and output prices" in rejected.json()["detail"]


def test_task_rejects_conflicting_manual_and_automatic_routing(client):
    account, headers = register(client, "auto-route-conflict@example.com")
    workspace_id = account["workspace"]["id"]
    payload = create_payload()
    payload["auto_route"] = True
    payload["provider_connection_id"] = "manual-connection"
    rejected = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=payload,
    )
    assert rejected.status_code == 400
    assert "either auto_route or provider_connection_id" in rejected.json()["detail"]



def test_task_checkpoint_endpoint_is_workspace_scoped_and_empty_until_steps_complete(client):
    account, headers = register(client, "checkpoint-api@example.com")
    _, outsider_headers = register(client, "checkpoint-outsider@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=create_payload(),
    ).json()

    response = client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/checkpoints",
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json() == []
    assert client.get(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/checkpoints",
        headers=outsider_headers,
    ).status_code == 404
