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
