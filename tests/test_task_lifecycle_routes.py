"""Tests for explicit task retry and cancellation propagation."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth_routes
import models
from database import Base, get_db
from main import app
from task_lifecycle_routes import assert_task_not_cancelled


@pytest.fixture()
def lifecycle_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client:
        yield client, factory
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _register(client, email):
    response = client.post("/auth/register", json={
        "full_name": "Lifecycle Tester",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": "Lifecycle Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def _payload():
    return {
        "title": "Retry a failed task",
        "goal": "Run a task again after its previous attempt failed.",
        "context": {},
        "max_steps": 5,
    }


def test_failed_task_can_be_manually_retried_and_audited(lifecycle_client):
    client, factory = lifecycle_client
    account, headers = _register(client, "retry-lifecycle@example.com")
    workspace_id = account["workspace"]["id"]
    created = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=_payload(),
    )
    task_id = created.json()["id"]

    db = factory()
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    task.status = "failed"
    task.attempt_count = 3
    task.error_summary = "temporary failure"
    task.completed_at = task.updated_at
    db.commit()
    db.close()

    response = client.post(
        f"/api/workspaces/{workspace_id}/tasks/{task_id}/retry",
        headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "id": task_id,
        "status": "queued",
        "attempt_count": 0,
    }

    db = factory()
    refreshed = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert refreshed.error_summary is None
    assert refreshed.completed_at is None
    assert refreshed.events[-1].event_type == "task.retried"
    assert refreshed.events[-1].payload["previous_attempt_count"] == 3
    db.close()


def test_dead_letter_queue_is_admin_only_and_retry_marks_receipt(lifecycle_client):
    client, factory = lifecycle_client
    account, headers = _register(client, "dead-letter-owner@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json=_payload()).json()
    db = factory()
    row = db.query(models.AgentTask).filter_by(id=task["id"]).one()
    row.status = "failed"
    row.attempt_count = 2
    row.error_summary = "Provider unavailable"
    db.add(models.AgentTaskDeadLetter(
        id="dead-letter-test-0001", task_id=row.id, workspace_id=workspace_id,
        failure_reason="Provider unavailable", failure_source="attempts_exhausted",
        attempt_count=2, status="open",
    ))
    db.commit()
    db.close()
    listed = client.get(f"/api/workspaces/{workspace_id}/tasks/dead-letters", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["task_id"] == task["id"]
    retried = client.post(f"/api/workspaces/{workspace_id}/tasks/{task['id']}/retry", headers=headers)
    assert retried.status_code == 200
    db = factory()
    assert db.query(models.AgentTaskDeadLetter).filter_by(task_id=task["id"]).one().status == "retried"
    db.close()


def test_dead_letter_queue_rejects_non_admin_members(lifecycle_client):
    client, factory = lifecycle_client
    owner, _ = _register(client, "dead-letter-admin@example.com")
    workspace_id = owner["workspace"]["id"]
    member, member_headers = _register(client, "dead-letter-member@example.com")
    db = factory()
    db.add(models.OrganizationMembership(user_id=member["user"]["id"], org_id=workspace_id, role="member"))
    db.commit()
    db.close()
    response = client.get(f"/api/workspaces/{workspace_id}/tasks/dead-letters", headers=member_headers)
    assert response.status_code == 403


def test_only_failed_tasks_can_be_retried(lifecycle_client):
    client, _ = lifecycle_client
    account, headers = _register(client, "retry-state@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json=_payload(),
    ).json()
    response = client.post(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/retry",
        headers=headers,
    )
    assert response.status_code == 409


def test_agent_executor_checks_persisted_cancellation(lifecycle_client):
    _, factory = lifecycle_client
    db = factory()
    user = models.User(
        email="cancel-check@example.com",
        full_name="Cancel Check",
        password_hash="not-a-real-password-hash",
    )
    org = models.Organization(name="Cancel Check Workspace", admin_api_key="cancel-check-key")
    db.add_all([user, org])
    db.flush()
    task = models.AgentTask(
        id="cancel-check-task",
        workspace_id=org.id,
        created_by_user_id=user.id,
        title="Stop task",
        goal="Stop when cancellation is requested.",
        status="cancel_requested",
        context_json={},
        max_steps=2,
        max_attempts=1,
        attempt_count=1,
    )
    db.add(task)
    db.commit()
    with pytest.raises(RuntimeError, match="cancellation requested"):
        assert_task_not_cancelled(db, task.id)
    task.status = "running"
    db.commit()
    assert_task_not_cancelled(db, task.id)
    db.close()


def test_task_approval_is_workspace_scoped_audited_and_resumable(lifecycle_client):
    client, factory = lifecycle_client
    account, headers = _register(client, "approval-owner@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json=_payload()).json()
    db = factory()
    row = db.query(models.AgentTask).filter_by(id=task["id"]).one()
    row.status = "waiting_approval"
    approval = models.AgentTaskApproval(
        id="approval-request-0001", task_id=row.id, workspace_id=workspace_id,
        step_key="agent.model_response.0", tool_name="workspace.projects.changes.stage",
        arguments_json={"project_id": "project-1", "changes": [{"path": "README.md"}]},
        summary="Stage a proposed README update", status="pending",
        requested_by_user_id=account["user"]["id"],
    )
    db.add(approval)
    db.commit()
    db.close()

    listed = client.get(f"/api/workspaces/{workspace_id}/tasks/{task['id']}/approvals", headers=headers)
    assert listed.status_code == 200
    assert listed.json()[0]["arguments"]["project_id"] == "project-1"

    decided = client.post(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/approvals/approval-request-0001/decision",
        headers=headers, json={"decision": "approve"},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    assert decided.json()["task_status"] == "queued"

    db = factory()
    refreshed = db.query(models.AgentTask).filter_by(id=task["id"]).one()
    saved = db.query(models.AgentTaskApproval).filter_by(id="approval-request-0001").one()
    assert saved.status == "approved"
    assert saved.decided_by_user_id == account["user"]["id"]
    assert refreshed.completed_at is None
    assert refreshed.events[-2].event_type == "approval.approved"
    assert refreshed.events[-1].event_type == "task.requeued_after_approval"
    db.close()


def test_approval_rejection_is_final_and_cannot_be_changed(lifecycle_client):
    client, factory = lifecycle_client
    account, headers = _register(client, "approval-reject@example.com")
    workspace_id = account["workspace"]["id"]
    task = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json=_payload()).json()
    db = factory()
    row = db.query(models.AgentTask).filter_by(id=task["id"]).one()
    row.status = "waiting_approval"
    db.add(models.AgentTaskApproval(
        id="approval-reject-0001", task_id=row.id, workspace_id=workspace_id,
        step_key="agent.model_response.0", tool_name="workspace.projects.changes.stage",
        arguments_json={}, summary="Stage changes", status="pending",
        requested_by_user_id=account["user"]["id"],
    ))
    db.commit()
    db.close()
    url = f"/api/workspaces/{workspace_id}/tasks/{task['id']}/approvals/approval-reject-0001/decision"
    rejected = client.post(url, headers=headers, json={"decision": "reject"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    repeated = client.post(url, headers=headers, json={"decision": "approve"})
    assert repeated.status_code == 409


def test_only_task_creator_or_workspace_admin_can_decide(lifecycle_client):
    client, factory = lifecycle_client
    owner, owner_headers = _register(client, "approval-owner-auth@example.com")
    workspace_id = owner["workspace"]["id"]
    task = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=owner_headers, json=_payload()).json()
    other, other_headers = _register(client, "approval-other-auth@example.com")
    db = factory()
    row = db.query(models.AgentTask).filter_by(id=task["id"]).one()
    row.status = "waiting_approval"
    db.add(models.AgentTaskApproval(
        id="approval-auth-0001", task_id=row.id, workspace_id=workspace_id,
        step_key="agent.model_response.0", tool_name="workspace.projects.changes.stage",
        arguments_json={}, summary="Stage changes", status="pending",
        requested_by_user_id=owner["user"]["id"],
    ))
    db.commit()
    db.close()
    response = client.post(
        f"/api/workspaces/{workspace_id}/tasks/{task['id']}/approvals/approval-auth-0001/decision",
        headers=other_headers, json={"decision": "approve"},
    )
    assert response.status_code == 404  # The caller is not a member of this workspace.
