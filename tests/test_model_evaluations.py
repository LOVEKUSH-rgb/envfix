"""Tests for budgeted, workspace-isolated empirical model evaluations."""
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

import auth_routes
import model_evaluation_routes
from database import Base, get_db
from main import app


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


def register(client, email):
    response = client.post("/auth/register", json={
        "full_name": "Evaluation Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": "Evaluation Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def add_connection(client, workspace_id, headers, label):
    response = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider": "openai", "label": label, "default_model": "test-model",
        "api_key": "sk-fake-evaluation-key-12345",
        "input_cost_per_million_usd": 1.0, "output_cost_per_million_usd": 2.0,
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_evaluation_compares_connections_records_usage_and_scores(client, monkeypatch):
    account, headers = register(client, "evaluation-owner@example.com")
    workspace_id = account["workspace"]["id"]
    first = add_connection(client, workspace_id, headers, "First model")
    second = add_connection(client, workspace_id, headers, "Second model")
    calls = []

    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature, system_prompt=None):
        calls.append((provider, prompt))
        return ('{"answer":"42"}', 12, 8)

    monkeypatch.setattr(model_evaluation_routes, "_call_provider", fake_call)
    response = client.post(f"/api/workspaces/{workspace_id}/model-evaluations", headers=headers, json={
        "connection_ids": [first["id"], second["id"]],
        "cases": [{"id": "json-answer", "prompt": "Return JSON", "expected_contains": ["42"], "require_json": True}],
        "max_cost_usd": 0.01,
        "max_output_tokens": 64,
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "completed"
    assert len(calls) == 2
    assert len(data["results"]) == 2
    assert data["results"][0]["score"] == 1.0
    assert data["results"][0]["manual_review_required"] is True
    usage = client.get(f"/api/workspaces/{workspace_id}/models/usage", headers=headers)
    assert usage.status_code == 200
    assert usage.json()["total_tokens"] == 40


def test_evaluation_budget_guard_blocks_before_provider_call(client, monkeypatch):
    account, headers = register(client, "evaluation-budget@example.com")
    workspace_id = account["workspace"]["id"]
    connection = add_connection(client, workspace_id, headers, "Budget model")

    async def unexpected_call(*args, **kwargs):
        raise AssertionError("Budget guard must run before model calls")

    monkeypatch.setattr(model_evaluation_routes, "_call_provider", unexpected_call)
    response = client.post(f"/api/workspaces/{workspace_id}/model-evaluations", headers=headers, json={
        "connection_ids": [connection["id"]],
        "cases": [{"id": "large", "prompt": "x" * 1000}],
        "max_cost_usd": 0.000001,
        "max_output_tokens": 1024,
    })
    assert response.status_code == 400
    assert "exceeds max_cost_usd" in response.json()["detail"]["message"]


def test_evaluation_results_are_workspace_isolated(client):
    owner, owner_headers = register(client, "evaluation-isolation-owner@example.com")
    outsider, outsider_headers = register(client, "evaluation-isolation-outsider@example.com")
    connection = add_connection(client, owner["workspace"]["id"], owner_headers, "Private model")
    run = client.post(
        f"/api/workspaces/{owner['workspace']['id']}/model-evaluations",
        headers=owner_headers,
        json={"connection_ids": [connection["id"]], "cases": [{"id": "case", "prompt": "hello"}], "max_cost_usd": 0.01},
    )
    assert run.status_code == 201, run.text
    run_id = run.json()["id"]
    denied = client.get(
        f"/api/workspaces/{owner['workspace']['id']}/model-evaluations/{run_id}",
        headers=outsider_headers,
    )
    assert denied.status_code == 404



def test_evaluation_stops_when_provider_usage_is_missing(client, monkeypatch):
    account, headers = register(client, "evaluation-no-usage@example.com")
    workspace_id = account["workspace"]["id"]
    connection = add_connection(client, workspace_id, headers, "Usage-less model")
    calls = []

    async def fake_call(*args, **kwargs):
        calls.append(True)
        return ("A response without usage metadata", 0, 0)

    monkeypatch.setattr(model_evaluation_routes, "_call_provider", fake_call)
    response = client.post(f"/api/workspaces/{workspace_id}/model-evaluations", headers=headers, json={
        "connection_ids": [connection["id"]],
        "cases": [
            {"id": "case-one", "prompt": "First prompt"},
            {"id": "case-two", "prompt": "Second prompt"},
        ],
        "max_cost_usd": 0.01,
        "max_output_tokens": 32,
    })
    assert response.status_code == 201, response.text
    data = response.json()
    assert len(calls) == 1
    assert data["status"] == "partial"
    assert data["cost_estimates_complete"] is False
    assert data["results"][0]["estimated_cost_usd"] is None
    assert data["results"][1]["status"] == "skipped"



def test_evaluation_cost_guard_includes_system_prompt_bytes(client, monkeypatch):
    account, headers = register(client, "evaluation-system-prompt@example.com")
    workspace_id = account["workspace"]["id"]
    connection = add_connection(client, workspace_id, headers, "System prompt budget model")

    async def unexpected_call(*args, **kwargs):
        raise AssertionError("System prompt bytes must be included in the preflight budget")

    monkeypatch.setattr(model_evaluation_routes, "_call_provider", unexpected_call)
    response = client.post(f"/api/workspaces/{workspace_id}/model-evaluations", headers=headers, json={
        "connection_ids": [connection["id"]],
        "cases": [{"id": "system-budget", "prompt": "x" * 1000}],
        "max_cost_usd": 0.00108,
        "max_output_tokens": 16,
    })
    assert response.status_code == 400
    assert "exceeds max_cost_usd" in response.json()["detail"]["message"]


def test_evaluation_expected_contains_values_are_bounded():
    from pydantic import ValidationError
    from model_evaluation_routes import EvaluationCase

    with pytest.raises(ValidationError):
        EvaluationCase(id="bounded", prompt="hello", expected_contains=["x" * 257])
