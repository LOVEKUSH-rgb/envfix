"""API coverage for reusable workspace agent workflows."""
import sys
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from cryptography.fernet import Fernet
BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path: sys.path.insert(0, str(BACKEND_DIR))
import auth_routes
from database import Base, get_db
from main import app

@pytest.fixture()
def workflow_client(monkeypatch):
    auth_routes._login_failure_buckets.clear()
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    def override_get_db():
        db = factory()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as client: yield client, factory
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()

def register(client, email):
    response = client.post("/auth/register", json={"full_name":"Workflow Tester","email":email,"password":"a-strong-test-password-123","workspace_name":"Workflow Workspace"})
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization":f"Bearer {account['access_token']}"}

def provider(client, workspace_id, headers):
    response = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider":"openai","label":"Workflow provider","default_model":"gpt-4o-mini",
        "api_key":"sk-test-workflow-provider-key","input_cost_per_million_usd":1.0,"output_cost_per_million_usd":2.0})
    assert response.status_code == 201, response.text
    return response.json()

def payload(connection_id, name="Daily research"):
    return {"name":name,"description":"Repeatable research task",
        "goal":"Prepare a concise, evidence-based research brief about developer AI tools.",
        "provider_connection_id":connection_id,"model_override":"gpt-4o-mini","free_only":False,
        "budget_limit_usd":0.05,"max_steps":8,"orchestration_enabled":False,"memory_enabled":False}

def test_workflow_create_list_and_manual_run_is_idempotent(workflow_client):
    client, factory = workflow_client
    account, headers = register(client,"workflow-owner@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client,workspace_id,headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows",headers=headers,json=payload(connection["id"]))
    assert created.status_code == 201, created.text
    workflow = created.json()
    assert workflow["enabled"] is True
    assert workflow["provider_connection_id"] == connection["id"]
    listed = client.get(f"/api/workspaces/{workspace_id}/workflows",headers=headers)
    assert listed.status_code == 200 and [x["id"] for x in listed.json()] == [workflow["id"]]
    run_url = f"/api/workspaces/{workspace_id}/workflows/{workflow['id']}/runs"
    run_headers = {**headers,"Idempotency-Key":"manual-click-0001"}
    first = client.post(run_url,headers=run_headers)
    second = client.post(run_url,headers=run_headers)
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["task_id"] == second.json()["task_id"]
    assert first.json()["status"] == "queued"
    assert first.json()["task"]["status"] == "queued"
    assert first.json()["task"]["events"][0]["event_type"] == "task.created"
    with factory() as db:
        import models
        assert db.query(models.AgentTask).filter(models.AgentTask.workspace_id == workspace_id).count() == 1
        task = db.query(models.AgentTask).filter(models.AgentTask.id == first.json()["task_id"]).one()
        assert task.context_json["workflow_id"] == workflow["id"]
        assert task.context_json["workflow_graph"]["version"] == 1
        assert task.context_json["workflow_graph_revision"] == 1
        assert task.context_json["workflow_run_id"] == first.json()["id"]
    history = client.get(run_url,headers=headers)
    assert history.status_code == 200 and len(history.json()) == 1

def test_workflow_access_is_workspace_scoped(workflow_client):
    client, _ = workflow_client
    owner, owner_headers = register(client,"workflow-scope-owner@example.com")
    _, outsider_headers = register(client,"workflow-scope-outsider@example.com")
    workspace_id = owner["workspace"]["id"]
    connection = provider(client,workspace_id,owner_headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows",headers=owner_headers,json=payload(connection["id"]))
    assert created.status_code == 201
    assert client.get(f"/api/workspaces/{workspace_id}/workflows",headers=outsider_headers).status_code == 404
    assert client.post(f"/api/workspaces/{workspace_id}/workflows/{created.json()['id']}/runs",headers=outsider_headers).status_code == 404

def test_workflow_requires_authentication_and_valid_provider(workflow_client):
    client, _ = workflow_client
    account, headers = register(client,"workflow-validation@example.com")
    workspace_id = account["workspace"]["id"]
    invalid = client.post(f"/api/workspaces/{workspace_id}/workflows",headers=headers,json=payload("missing-provider"))
    assert invalid.status_code == 404
    assert client.post(f"/api/workspaces/{workspace_id}/workflows",json=payload("missing-provider")).status_code == 401

def test_free_only_workflow_rejects_non_openrouter_provider(workflow_client):
    client, _ = workflow_client
    account, headers = register(client,"workflow-free-only@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client,workspace_id,headers)
    data = payload(connection["id"])
    data["free_only"] = True
    response = client.post(f"/api/workspaces/{workspace_id}/workflows",headers=headers,json=data)
    assert response.status_code == 400
    assert "OpenRouter" in response.json()["detail"]

def test_duplicate_workflow_name_is_rejected(workflow_client):
    client, _ = workflow_client
    account, headers = register(client,"workflow-duplicate@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client,workspace_id,headers)
    url = f"/api/workspaces/{workspace_id}/workflows"
    assert client.post(url,headers=headers,json=payload(connection["id"])).status_code == 201
    assert client.post(url,headers=headers,json=payload(connection["id"])).status_code == 409

def test_disabled_workflow_cannot_be_run(workflow_client):
    client, _ = workflow_client
    account, headers = register(client,"workflow-disabled@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client,workspace_id,headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows",headers=headers,json=payload(connection["id"]))
    workflow_id = created.json()["id"]
    disabled = client.patch(f"/api/workspaces/{workspace_id}/workflows/{workflow_id}",headers=headers,json={"enabled":False})
    assert disabled.status_code == 200 and disabled.json()["enabled"] is False
    run = client.post(f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/runs",headers=headers)
    assert run.status_code == 409



def test_workflow_schedule_crud_bounds_and_disable(workflow_client):
    client, _ = workflow_client
    account, headers = register(client, "workflow-schedule-api@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client, workspace_id, headers)
    created = client.post(
        f"/api/workspaces/{workspace_id}/workflows",
        headers=headers, json=payload(connection["id"]),
    )
    workflow_id = created.json()["id"]
    root = f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/schedule"
    assert client.get(root, headers=headers).status_code == 200
    assert client.get(root, headers=headers).json() is None
    invalid = client.put(root, headers=headers, json={"interval_minutes": 14, "enabled": True})
    assert invalid.status_code == 422
    saved = client.put(root, headers=headers, json={"interval_minutes": 60, "enabled": True})
    assert saved.status_code == 200, saved.text
    assert saved.json()["interval_minutes"] == 60
    assert saved.json()["enabled"] is True
    assert saved.json()["next_run_at"]
    updated = client.put(root, headers=headers, json={"interval_minutes": 120, "enabled": False})
    assert updated.status_code == 200
    assert updated.json()["interval_minutes"] == 120
    assert updated.json()["enabled"] is False
    client.put(root, headers=headers, json={"interval_minutes": 30, "enabled": True})
    disabled = client.patch(
        f"/api/workspaces/{workspace_id}/workflows/{workflow_id}",
        headers=headers, json={"enabled": False},
    )
    assert disabled.status_code == 200
    assert client.get(root, headers=headers).json()["enabled"] is False
    assert client.put(root, headers=headers, json={"interval_minutes": 30, "enabled": True}).status_code == 409
    assert client.delete(root, headers=headers).status_code == 204
    assert client.get(root, headers=headers).json() is None


def test_due_schedule_creates_one_durable_agent_task(workflow_client):
    client, factory = workflow_client
    account, headers = register(client, "workflow-schedule-worker@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client, workspace_id, headers)
    created = client.post(
        f"/api/workspaces/{workspace_id}/workflows",
        headers=headers, json=payload(connection["id"]),
    )
    workflow_id = created.json()["id"]
    client.put(
        f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/schedule",
        headers=headers, json={"interval_minutes": 15, "enabled": True},
    )
    with factory() as db:
        import models
        from datetime import datetime, timedelta, timezone
        from workflow_scheduler import schedule_workflows_once
        schedule = db.query(models.AgentWorkflowSchedule).filter_by(workflow_id=workflow_id).one()
        schedule.next_run_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
        queued = schedule_workflows_once(db)
        assert queued == 1
        runs = db.query(models.AgentWorkflowRun).filter_by(workflow_id=workflow_id).all()
        tasks = db.query(models.AgentTask).filter_by(workspace_id=workspace_id).all()
        assert len(runs) == 1
        assert runs[0].status == "queued"
        assert runs[0].task_id == tasks[0].id
        assert tasks[0].context_json["trigger"] == "schedule"
        assert tasks[0].context_json["workflow_graph"]["version"] == 1
        assert tasks[0].context_json["workflow_graph_revision"] == 1
        assert tasks[0].context_json["workflow_run_id"] == runs[0].id
        assert schedule.next_run_at.replace(tzinfo=timezone.utc) > datetime.now(timezone.utc)
        assert schedule.last_run_at is not None
        assert schedule_workflows_once(db) == 0
        assert db.query(models.AgentTask).filter_by(workspace_id=workspace_id).count() == 1


def test_workflow_graph_defaults_save_revision_and_validation(workflow_client):
    client, _ = workflow_client
    account, headers = register(client, "workflow-graph-api@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client, workspace_id, headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows", headers=headers, json=payload(connection["id"]))
    workflow_id = created.json()["id"]
    root = f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/graph"
    initial = client.get(root, headers=headers)
    assert initial.status_code == 200 and initial.json()["revision"] == 1
    assert [node["type"] for node in initial.json()["graph"]["nodes"]] == ["trigger.manual", "agent.execute"]
    graph = {"version": 1, "nodes": [
        {"id":"start","type":"trigger.webhook","label":"GitHub push","config":{"event_type":"push"}},
        {"id":"review","type":"agent.execute","label":"Review change","config":{"instruction":"Review the event."}},
        {"id":"gate","type":"approval","label":"Human approval","config":{}},
    ], "edges":[{"source":"start","target":"review"},{"source":"review","target":"gate"}]}
    saved = client.put(root, headers=headers, json={"revision":1,"graph":graph})
    assert saved.status_code == 200, saved.text
    assert saved.json()["revision"] == 2
    assert client.put(root, headers=headers, json={"revision":1,"graph":graph}).status_code == 409


def test_workflow_graph_rejects_cycles_and_unauthorized_edit(workflow_client):
    client, _ = workflow_client
    account, headers = register(client, "workflow-graph-owner@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client, workspace_id, headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows", headers=headers, json=payload(connection["id"]))
    root = f"/api/workspaces/{workspace_id}/workflows/{created.json()['id']}/graph"
    graph = {"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"agent","type":"agent.execute","label":"Agent","config":{}},
        {"id":"gate","type":"approval","label":"Review","config":{}},
    ],"edges":[{"source":"start","target":"agent"},{"source":"agent","target":"gate"},{"source":"gate","target":"agent"}]}
    assert client.put(root,headers=headers,json={"revision":1,"graph":graph}).status_code == 422
    other = client.post("/auth/register",json={"full_name":"Other","email":"workflow-graph-outsider@example.com","password":"a-strong-test-password-123","workspace_name":"Other"})
    outsider = {"Authorization":f"Bearer {other.json()['access_token']}"}
    valid_graph = {"version":1,"nodes":[{"id":"start","type":"trigger.manual","label":"Start","config":{}},{"id":"agent","type":"agent.execute","label":"Agent","config":{}}],"edges":[{"source":"start","target":"agent"}]}
    assert client.put(root,headers=outsider,json={"revision":1,"graph":valid_graph}).status_code == 404



def test_workflow_metrics_aggregate_durable_execution_without_exposing_payloads(workflow_client):
    from datetime import datetime, timedelta, timezone
    import uuid
    import models

    client, factory = workflow_client
    account, headers = register(client, "workflow-metrics-owner@example.com")
    workspace_id = account["workspace"]["id"]
    connection = provider(client, workspace_id, headers)
    created = client.post(f"/api/workspaces/{workspace_id}/workflows", headers=headers, json=payload(connection["id"]))
    workflow_id = created.json()["id"]
    runs_url = f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/runs"
    first = client.post(runs_url, headers={**headers, "Idempotency-Key":"metrics-run-0001"})
    second = client.post(runs_url, headers={**headers, "Idempotency-Key":"metrics-run-0002"})
    assert first.status_code == 201 and second.status_code == 201
    now = datetime.now(timezone.utc)
    with factory() as db:
        succeeded = db.query(models.AgentTask).filter_by(id=first.json()["task_id"]).one()
        failed = db.query(models.AgentTask).filter_by(id=second.json()["task_id"]).one()
        succeeded.status, succeeded.attempt_count = "succeeded", 2
        succeeded.started_at, succeeded.completed_at = now - timedelta(seconds=100), now - timedelta(seconds=10)
        failed.status, failed.attempt_count = "failed", 3
        failed.started_at, failed.completed_at = now - timedelta(seconds=60), now
        db.add_all([
            models.AgentTaskEvent(task_id=succeeded.id, event_type="task.started", message="Started"),
            models.AgentTaskEvent(task_id=succeeded.id, event_type="task.succeeded", message="Completed"),
            models.AgentTaskEvent(task_id=failed.id, event_type="task.failed", message="Failed safely"),
            models.AgentTaskDeadLetter(id=str(uuid.uuid4()), task_id=failed.id, workspace_id=workspace_id,
                failure_reason="redacted failure", failure_source="attempts_exhausted", attempt_count=3, status="open"),
        ])
        db.commit()
    metrics_url = f"/api/workspaces/{workspace_id}/workflows/{workflow_id}/metrics"
    response = client.get(f"{metrics_url}?days=30", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["total_runs"] == data["sampled_runs"] == 2
    assert data["truncated"] is False
    assert data["status_counts"] == {"succeeded": 1, "failed": 1}
    assert data["terminal_runs"] == 2 and data["success_rate"] == 0.5
    assert data["average_duration_seconds"] == 75.0
    assert data["total_attempts"] == 5 and data["open_dead_letters"] == 1
    assert data["event_counts"] == {"task.created": 2, "task.failed": 1, "task.started": 1, "task.succeeded": 1}
    assert "redacted failure" not in response.text
    assert client.get(f"{metrics_url}?days=0", headers=headers).status_code == 422
    _, outsider_headers = register(client, "workflow-metrics-outsider@example.com")
    assert client.get(metrics_url, headers=outsider_headers).status_code == 404
