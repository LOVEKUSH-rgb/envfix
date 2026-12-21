"""API coverage for workspace empirical quality-aware routing."""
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
        "full_name": "Routing Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": "Routing Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def add_connection(client, workspace_id, headers, provider, label):
    response = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider": provider, "label": label, "default_model": "routing-test-model",
        "api_key": "sk-fake-" + label.lower().replace(" ", "-") + "-key",
        "input_cost_per_million_usd": 1.0 if provider == "openai" else 0.5,
        "output_cost_per_million_usd": 2.0 if provider == "openai" else 1.0,
    })
    assert response.status_code == 201, response.text
    return response.json()


def seed_evaluations(client, workspace_id, headers, connections, monkeypatch):
    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature, system_prompt=None):
        return ("good answer" if provider == "openai" else "weak answer", 8, 5)

    monkeypatch.setattr(model_evaluation_routes, "_call_provider", fake_call)
    cases = [
        {"id": "case-one", "prompt": "Answer test one", "expected_contains": ["good"]},
        {"id": "case-two", "prompt": "Answer test two", "expected_contains": ["good"]},
    ]
    for _ in range(2):
        response = client.post(
            f"/api/workspaces/{workspace_id}/model-evaluations",
            headers=headers,
            json={
                "connection_ids": [item["id"] for item in connections],
                "cases": cases,
                "max_cost_usd": 0.05,
                "max_output_tokens": 64,
            },
        )
        assert response.status_code == 201, response.text


def test_quality_profiles_and_task_routing_use_real_workspace_evaluations(client, monkeypatch):
    account, headers = register(client, "quality-routing-owner@example.com")
    workspace_id = account["workspace"]["id"]
    openai = add_connection(client, workspace_id, headers, "openai", "Quality model")
    groq = add_connection(client, workspace_id, headers, "groq", "Budget model")
    seed_evaluations(client, workspace_id, headers, [openai, groq], monkeypatch)

    profiles = client.get(
        f"/api/workspaces/{workspace_id}/models/routing-profiles", headers=headers
    )
    assert profiles.status_code == 200, profiles.text
    by_id = {item["connection_id"]: item for item in profiles.json()["connections"]}
    assert by_id[openai["id"]]["quality"]["eligible"] is True
    assert by_id[openai["id"]]["quality"]["quality_score"] == 1.0
    assert by_id[groq["id"]]["quality"]["quality_score"] == 0.0

    task = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json={
        "title": "Route using evidence",
        "goal": "Choose the best measured provider for this task.",
        "auto_route": True,
        "routing_strategy": "quality_first",
        "budget_limit_usd": 0.05,
        "max_steps": 1,
    })
    assert task.status_code == 201, task.text
    data = task.json()
    assert data["provider_connection_id"] == openai["id"]
    assert data["max_attempts"] == 1
    routing_event = next(event for event in data["events"] if event["event_type"] == "task.created")
    routing = routing_event["payload"]["routing"]
    assert routing["strategy"] == "quality_first"
    assert routing["quality_score"] == 1.0
    assert routing["quality_samples"] == 4
    assert routing["quality_distinct_cases"] == 2


def test_quality_routing_requires_sufficient_evaluation_evidence(client):
    account, headers = register(client, "quality-routing-no-data@example.com")
    workspace_id = account["workspace"]["id"]
    add_connection(client, workspace_id, headers, "openai", "Unbenchmarked model")
    response = client.post(f"/api/workspaces/{workspace_id}/tasks", headers=headers, json={
        "title": "Require evidence",
        "goal": "Do not silently choose a model without evaluation data.",
        "auto_route": True,
        "routing_strategy": "quality_first",
        "max_steps": 1,
    })
    assert response.status_code == 400
    assert "at least 3 scored evaluation results" in response.json()["detail"]


def test_routing_profiles_are_workspace_scoped(client):
    owner, owner_headers = register(client, "quality-routing-private@example.com")
    outsider, outsider_headers = register(client, "quality-routing-outsider@example.com")
    response = client.get(
        f"/api/workspaces/{owner['workspace']['id']}/models/routing-profiles",
        headers=outsider_headers,
    )
    assert response.status_code == 404
