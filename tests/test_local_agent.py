"""Security and workspace-isolation tests for local agent pairing."""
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
import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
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
    app.state.testing_session = testing_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _register(client, email):
    response = client.post("/auth/register", json={
        "full_name": "Local Agent Test", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": "Agent Workspace",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_pairing_code_is_one_time_and_token_is_never_returned_again(client):
    account = _register(client, "agent-owner@example.com")
    headers = {"Authorization": "Bearer " + account["access_token"]}
    workspace_id = account["workspace"]["id"]
    created = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
                          headers=headers, json={"label": "Windows laptop"})
    assert created.status_code == 201, created.text
    code = created.json()["pairing_code"]
    assert len(code) >= 30

    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Dev PC", "platform": "windows",
    })
    assert paired.status_code == 201, paired.text
    token = paired.json()["agent_token"]
    assert len(token) >= 60
    assert "token_hash" not in paired.json()

    second = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Second PC", "platform": "windows",
    })
    assert second.status_code == 401

    heartbeat = client.post("/local-agents/heartbeat",
        headers={"Authorization": "Bearer " + token},
        json={"ollama_reachable": True, "models": ["llama3.1:8b", "../unsafe"], "agent_version": "0.1.0"})
    assert heartbeat.status_code == 200, heartbeat.text

    listed = client.get(f"/local-agents/workspaces/{workspace_id}", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["models"] == ["llama3.1:8b"]
    assert listed.json()["items"][0]["ollama_reachable"] is True


def test_revocation_immediately_invalidates_agent_token(client):
    account = _register(client, "agent-revoke@example.com")
    headers = {"Authorization": "Bearer " + account["access_token"]}
    workspace_id = account["workspace"]["id"]
    code_response = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
                                headers=headers, json={"label": "Revocation test"})
    code = code_response.json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Revocable", "platform": "windows",
    }).json()
    token = paired["agent_token"]

    revoked = client.delete(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}", headers=headers)
    assert revoked.status_code == 200
    denied = client.post("/local-agents/heartbeat", headers={"Authorization": "Bearer " + token},
                         json={"ollama_reachable": False, "models": []})
    assert denied.status_code == 401


def test_pairing_and_agent_inventory_are_workspace_isolated(client):
    owner = _register(client, "agent-isolation-owner@example.com")
    other = _register(client, "agent-isolation-other@example.com")
    owner_headers = {"Authorization": "Bearer " + owner["access_token"]}
    other_headers = {"Authorization": "Bearer " + other["access_token"]}
    owner_workspace = owner["workspace"]["id"]
    other_workspace = other["workspace"]["id"]

    code = client.post(f"/local-agents/workspaces/{owner_workspace}/pairing-codes",
                       headers=owner_headers, json={"label": "Owner device"}).json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Owner PC", "platform": "windows",
    }).json()
    assert client.get(f"/local-agents/workspaces/{owner_workspace}", headers=other_headers).status_code == 404
    assert client.delete(f"/local-agents/workspaces/{other_workspace}/{paired['agent_id']}",
                         headers=other_headers).status_code == 404


def test_local_inference_requires_admin_enabled_capability_and_runs_via_agent(client):
    account = _register(client, "agent-inference-owner@example.com")
    headers = {"Authorization": "Bearer " + account["access_token"]}
    workspace_id = account["workspace"]["id"]
    code = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
                       headers=headers, json={"label": "Inference PC"}).json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Inference PC", "platform": "windows",
    }).json()
    token = paired["agent_token"]
    agent_headers = {"Authorization": "Bearer " + token}
    client.post("/local-agents/heartbeat", headers=agent_headers,
                json={"ollama_reachable": True, "models": ["llama3.1:8b"]})

    denied = client.post(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference",
        headers=headers, json={"model": "llama3.1:8b", "prompt": "hello"})
    assert denied.status_code == 403

    enabled = client.patch(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference-capability?enabled=true",
                           headers=headers)
    assert enabled.status_code == 200
    created = client.post(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference",
        headers=headers, json={"model": "llama3.1:8b", "prompt": "hello"})
    assert created.status_code == 202, created.text
    request_id = created.json()["id"]

    claimed = client.get("/local-agents/inference/next", headers=agent_headers)
    assert claimed.status_code == 200
    assert claimed.json()["request"]["id"] == request_id
    assert claimed.json()["request"]["prompt"] == "hello"

    result = client.post(f"/local-agents/inference/{request_id}/result", headers=agent_headers,
                         json={"output": "hello from local model", "error": ""})
    assert result.status_code == 200
    status = client.get(f"/local-agents/workspaces/{workspace_id}/inference/{request_id}", headers=headers)
    assert status.status_code == 200
    assert status.json()["status"] == "completed"
    assert status.json()["output"] == "hello from local model"


def test_local_inference_rejects_unreported_model_and_cross_workspace_agent(client):
    owner = _register(client, "agent-inference-isolation@example.com")
    other = _register(client, "agent-inference-other@example.com")
    owner_headers = {"Authorization": "Bearer " + owner["access_token"]}
    other_headers = {"Authorization": "Bearer " + other["access_token"]}
    workspace_id = owner["workspace"]["id"]
    other_workspace = other["workspace"]["id"]
    code = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
                       headers=owner_headers, json={"label": "Isolated PC"}).json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "PC", "platform": "windows",
    }).json()
    agent_headers = {"Authorization": "Bearer " + paired["agent_token"]}
    client.post("/local-agents/heartbeat", headers=agent_headers,
                json={"ollama_reachable": True, "models": ["llama3.1:8b"]})
    assert client.patch(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference-capability?enabled=true",
                        headers=owner_headers).status_code == 200
    wrong_model = client.post(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference",
        headers=owner_headers, json={"model": "not-installed", "prompt": "hello"})
    assert wrong_model.status_code == 422
    cross = client.post(f"/local-agents/workspaces/{other_workspace}/{paired['agent_id']}/inference",
        headers=other_headers, json={"model": "llama3.1:8b", "prompt": "hello"})
    assert cross.status_code == 404


def test_local_gateway_records_ollama_usage_without_claiming_hosted_cost(client):
    account = _register(client, "local-gateway-usage@example.com")
    headers = {"Authorization": "Bearer " + account["access_token"]}
    workspace_id = account["workspace"]["id"]
    code = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
        headers=headers, json={"label": "Gateway PC"}).json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Gateway PC", "platform": "windows"}).json()
    agent_headers = {"Authorization": "Bearer " + paired["agent_token"]}
    client.post("/local-agents/heartbeat", headers=agent_headers,
        json={"ollama_reachable": True, "models": ["llama3.1:8b"]})
    assert client.patch(f"/local-agents/workspaces/{workspace_id}/{paired['agent_id']}/inference-capability?enabled=true",
        headers=headers).status_code == 200
    queued = client.post(f"/api/workspaces/{workspace_id}/models/local-generate", headers=headers,
        json={"local_agent_id": paired["agent_id"], "model": "llama3.1:8b", "prompt": "hello"})
    assert queued.status_code == 202, queued.text
    request_id = queued.json()["request_id"]
    assert client.get("/local-agents/inference/next", headers=agent_headers).json()["request"]["id"] == request_id
    assert client.post(f"/local-agents/inference/{request_id}/result", headers=agent_headers,
        json={"output": "local answer", "prompt_tokens": 7, "completion_tokens": 11}).status_code == 200
    status = client.get(f"/api/workspaces/{workspace_id}/models/local-requests/{request_id}", headers=headers)
    assert status.status_code == 200 and status.json()["status"] == "completed"
    assert status.json()["usage"]["total_tokens"] == 18
    assert status.json()["usage"]["estimated_cost_usd"] is None
    usage = client.get(f"/api/workspaces/{workspace_id}/models/usage", headers=headers).json()
    assert usage["items"][0]["provider"] == "ollama"
    assert usage["items"][0]["total_tokens"] == 18
    assert usage["items"][0]["estimated_cost_usd"] is None


def test_local_gateway_rejects_disabled_device(client):
    account = _register(client, "local-gateway-disabled@example.com")
    headers = {"Authorization": "Bearer " + account["access_token"]}
    workspace_id = account["workspace"]["id"]
    code = client.post(f"/local-agents/workspaces/{workspace_id}/pairing-codes",
        headers=headers, json={"label": "Disabled PC"}).json()["pairing_code"]
    paired = client.post("/local-agents/pair", json={
        "pairing_code": code, "name": "Disabled PC", "platform": "windows"}).json()
    agent_headers = {"Authorization": "Bearer " + paired["agent_token"]}
    client.post("/local-agents/heartbeat", headers=agent_headers,
        json={"ollama_reachable": True, "models": ["llama3.1:8b"]})
    denied = client.post(f"/api/workspaces/{workspace_id}/models/local-generate", headers=headers,
        json={"local_agent_id": paired["agent_id"], "model": "llama3.1:8b", "prompt": "hello"})
    assert denied.status_code == 403
