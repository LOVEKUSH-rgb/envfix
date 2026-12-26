"""Tests for provider-neutral model generation and token accounting."""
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
import provider_routes  # noqa: E402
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
        "full_name": "Model Tester",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": "Model Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def create_connection(client, workspace_id, headers, pricing=True):
    payload = {
        "provider": "openai",
        "label": "Test OpenAI",
        "default_model": "test-model",
        "api_key": "sk-fake-model-key-123456789",
    }
    if pricing:
        payload["input_cost_per_million_usd"] = 2.0
        payload["output_cost_per_million_usd"] = 8.0
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json=payload,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_generate_logs_usage_and_estimated_cost(client, monkeypatch):
    account, headers = register(client, "model-usage@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature):
        assert provider == "openai"
        assert api_key == "sk-fake-model-key-123456789"
        assert model == "test-model"
        return "A test answer", 20, 10

    monkeypatch.setattr(model_gateway, "_call_provider", fake_call)
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate",
        headers=headers,
        json={
            "connection_id": connection["id"],
            "prompt": "Hello model",
            "max_output_tokens": 10,
            "preflight_cost_limit_usd": 0.01,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["content"] == "A test answer"
    assert data["usage"]["prompt_tokens"] == 20
    assert data["usage"]["completion_tokens"] == 10
    assert data["usage"]["estimated_cost_usd"] == pytest.approx(0.00012)

    usage = client.get(
        f"/api/workspaces/{workspace_id}/models/usage",
        headers=headers,
    )
    assert usage.status_code == 200
    assert usage.json()["total_tokens"] == 30
    assert usage.json()["items"][0]["request_id"] == data["request_id"]


def test_preflight_cost_guard_blocks_before_provider_call(client, monkeypatch):
    account, headers = register(client, "model-budget@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def unexpected_call(*args, **kwargs):
        raise AssertionError("Provider must not be called when preflight estimate exceeds the limit")

    monkeypatch.setattr(model_gateway, "_call_provider", unexpected_call)
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate",
        headers=headers,
        json={
            "connection_id": connection["id"],
            "prompt": "A longer prompt that should exceed this tiny preflight limit",
            "max_output_tokens": 100,
            "preflight_cost_limit_usd": 0.000001,
        },
    )
    assert response.status_code == 400
    assert "preflight estimate" in response.json()["detail"]


def test_cost_guard_requires_configured_provider_prices(client, monkeypatch):
    account, headers = register(client, "model-no-pricing@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers, pricing=False)
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate",
        headers=headers,
        json={
            "connection_id": connection["id"],
            "prompt": "Hello",
            "preflight_cost_limit_usd": 0.1,
        },
    )
    assert response.status_code == 400
    assert "Configure both input and output token prices" in response.json()["detail"]


def test_disabled_connection_cannot_generate(client, monkeypatch):
    account, headers = register(client, "model-disabled@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)
    disabled = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/disable",
        headers=headers,
    )
    assert disabled.status_code == 200
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate",
        headers=headers,
        json={"connection_id": connection["id"], "prompt": "Hello"},
    )
    assert response.status_code == 404


def test_model_gateway_enforces_workspace_isolation(client):
    owner, owner_headers = register(client, "model-owner@example.com")
    _, outsider_headers = register(client, "model-outsider@example.com")
    workspace_id = owner["workspace"]["id"]
    response = client.get(
        f"/api/workspaces/{workspace_id}/models/usage",
        headers=outsider_headers,
    )
    assert response.status_code == 404



def test_openrouter_free_router_overrides_connection_prices_and_accounts_zero_cost(client, monkeypatch):
    account, headers = register(client, "model-openrouter-free@example.com")
    workspace_id = account["workspace"]["id"]
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openrouter",
            "label": "OpenRouter",
            "default_model": "openrouter/free",
            "api_key": "sk-or-v1-fake-openrouter-key-123456",
            "input_cost_per_million_usd": 9.0,
            "output_cost_per_million_usd": 18.0,
        },
    )
    assert response.status_code == 201, response.text
    connection = response.json()

    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature):
        assert provider == "openrouter"
        assert api_key == "sk-or-v1-fake-openrouter-key-123456"
        assert model == "openrouter/free"
        return "A free answer", 100, 25

    monkeypatch.setattr(model_gateway, "_call_provider", fake_call)
    result = client.post(
        f"/api/workspaces/{workspace_id}/models/generate",
        headers=headers,
        json={
            "connection_id": connection["id"],
            "prompt": "Hello free model",
            "preflight_cost_limit_usd": 0.000001,
        },
    )
    assert result.status_code == 200, result.text
    assert result.json()["usage"]["estimated_cost_usd"] == 0.0
    assert result.json()["usage"]["preflight_estimate_usd"] == 0.0
    assert result.json()["free_only"] is False

    usage = client.get(f"/api/workspaces/{workspace_id}/models/usage", headers=headers)
    assert usage.status_code == 200
    assert usage.json()["items"][0]["estimated_cost_usd"] == 0.0

def test_provider_usage_parser_supports_each_provider():
    openai = {
        "choices": [{"message": {"content": "OpenAI answer"}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    }
    anthropic = {
        "content": [{"type": "text", "text": "Claude answer"}],
        "usage": {"input_tokens": 12, "output_tokens": 8},
    }
    gemini = {
        "candidates": [{"content": {"parts": [{"text": "Gemini answer"}]}}],
        "usageMetadata": {"promptTokenCount": 13, "candidatesTokenCount": 9},
    }
    assert model_gateway._usage_values("openai", openai) == ("OpenAI answer", 11, 7)
    assert model_gateway._usage_values("groq", openai) == ("OpenAI answer", 11, 7)
    assert model_gateway._usage_values("openrouter", openai) == ("OpenAI answer", 11, 7)
    assert model_gateway._usage_values("anthropic", anthropic) == ("Claude answer", 12, 8)
    assert model_gateway._usage_values("gemini", gemini) == ("Gemini answer", 13, 9)


def test_provider_connection_health_checks_key_without_generating_tokens(client, monkeypatch):
    account, headers = register(client, "provider-health@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def fake_catalog(provider, api_key):
        assert provider == "openai"
        assert api_key == "sk-fake-model-key-123456789"
        return {"status": "connected", "model_ids": ["test-model", "another-model"]}

    monkeypatch.setattr(provider_routes, "_fetch_provider_models", fake_catalog)
    result = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/test",
        headers=headers,
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["status"] == "connected"
    assert body["credential_valid"] is True
    assert body["default_model_available"] is True
    assert body["model_count"] == 2
    assert body["uses_model_tokens"] is False
    assert "sk-fake-model-key-123456789" not in result.text
    assert "api_key" not in body


def test_provider_connection_health_reports_missing_model_and_rejects_nonmember(client, monkeypatch):
    account, headers = register(client, "provider-health-missing@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def fake_catalog(provider, api_key):
        return {"status": "connected", "model_ids": ["different-model"]}

    monkeypatch.setattr(provider_routes, "_fetch_provider_models", fake_catalog)
    result = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/test",
        headers=headers,
    )
    assert result.status_code == 200
    assert result.json()["status"] == "model_not_found"
    assert result.json()["credential_valid"] is True
    assert result.json()["default_model_available"] is False

    _, outsider_headers = register(client, "provider-health-outsider@example.com")
    denied = client.post(
        f"/api/workspaces/{workspace_id}/providers/{connection['id']}/test",
        headers=outsider_headers,
    )
    assert denied.status_code == 404

def test_verified_openrouter_free_variant_ignores_configured_paid_prices(client, monkeypatch):
    account, headers = register(client, "model-openrouter-variant-free@example.com")
    workspace_id = account["workspace"]["id"]
    response = client.post(
        f"/api/workspaces/{workspace_id}/providers",
        headers=headers,
        json={
            "provider": "openrouter", "label": "OpenRouter",
            "default_model": "vendor/model:free",
            "api_key": "sk-or-v1-fake-openrouter-key-123456",
            "input_cost_per_million_usd": 7.0,
            "output_cost_per_million_usd": 15.0,
        },
    )
    assert response.status_code == 201, response.text
    connection = response.json()
    async def fake_free_check(model_id):
        assert model_id == "vendor/model:free"
        return True
    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature):
        return "Free variant answer", 100, 50
    monkeypatch.setattr(model_gateway, "is_currently_free_openrouter_model", fake_free_check)
    monkeypatch.setattr(model_gateway, "_call_provider", fake_call)
    result = client.post(
        f"/api/workspaces/{workspace_id}/models/generate", headers=headers,
        json={"connection_id": connection["id"], "prompt": "Hello", "free_only": True},
    )
    assert result.status_code == 200, result.text
    assert result.json()["usage"]["estimated_cost_usd"] == 0.0


def test_free_only_mode_rejects_non_openrouter_connections(client):
    account, headers = register(client, "model-free-only-reject@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers, pricing=True)
    result = client.post(
        f"/api/workspaces/{workspace_id}/models/generate", headers=headers,
        json={"connection_id": connection["id"], "prompt": "Hello", "free_only": True},
    )
    assert result.status_code == 400
    assert "no paid fallback" in result.json()["detail"]




def test_usage_summary_aggregates_period_beyond_recent_request_limit(client, monkeypatch):
    account, headers = register(client, "model-usage-summary@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def fake_call(provider, api_key, model, prompt, max_output_tokens, temperature):
        return "A test answer", 20, 5

    monkeypatch.setattr(model_gateway, "_call_provider", fake_call)
    for model in ["test-model-a", "test-model-b", "test-model-c"]:
        response = client.post(
            f"/api/workspaces/{workspace_id}/models/generate",
            headers=headers,
            json={"connection_id": connection["id"], "model": model, "prompt": "usage test"},
        )
        assert response.status_code == 200, response.text

    usage = client.get(
        f"/api/workspaces/{workspace_id}/models/usage?limit=1&days=30",
        headers=headers,
    )
    assert usage.status_code == 200, usage.text
    data = usage.json()
    assert data["returned"] == 1
    assert data["total_tokens"] == 25  # Existing recent-item totals remain backward compatible.
    assert data["period"]["request_count"] == 3
    assert data["period"]["total_tokens"] == 75
    assert data["period"]["priced_requests"] == 3
    assert data["period"]["unpriced_requests"] == 0
    assert data["period"]["cost_estimates_complete"] is True
    assert len(data["daily"]) == 1
    assert data["daily"][0]["requests"] == 3
    assert data["daily"][0]["total_tokens"] == 75
    assert data["providers"][0]["provider"] == "openai"
    assert data["providers"][0]["requests"] == 3


def test_usage_summary_validates_period_and_preserves_workspace_isolation(client):
    account, headers = register(client, "model-usage-period@example.com")
    workspace_id = account["workspace"]["id"]
    invalid = client.get(
        f"/api/workspaces/{workspace_id}/models/usage?days=365",
        headers=headers,
    )
    assert invalid.status_code == 422
    _, outsider_headers = register(client, "model-usage-period-outsider@example.com")
    denied = client.get(
        f"/api/workspaces/{workspace_id}/models/usage?days=30",
        headers=outsider_headers,
    )
    assert denied.status_code == 404

def test_streaming_generation_preserves_roles_and_records_usage(client, monkeypatch):
    account, headers = register(client, "model-stream@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def fake_stream(provider, api_key, model, messages, max_output_tokens, temperature):
        assert provider == "openai"
        assert messages[-3:] == [
            {"role": "user", "content": "First question"},
            {"role": "assistant", "content": "First answer"},
            {"role": "user", "content": "Follow up"},
        ]
        yield {"type": "delta", "content": "A streamed "}
        yield {"type": "delta", "content": "answer"}
        yield {"type": "usage", "prompt_tokens": 14, "completion_tokens": 6}

    monkeypatch.setattr(model_gateway, "_stream_provider", fake_stream)
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate-stream",
        headers=headers,
        json={
            "connection_id": connection["id"],
            "messages": [
                {"role": "user", "content": "First question"},
                {"role": "assistant", "content": "First answer"},
                {"role": "user", "content": "Follow up"},
            ],
            "max_output_tokens": 64,
        },
    )
    assert response.status_code == 200, response.text
    events = [line[6:] for line in response.text.splitlines() if line.startswith("data: ")]
    payloads = [__import__("json").loads(line) for line in events]
    assert [item["content"] for item in payloads if item["type"] == "delta"] == ["A streamed ", "answer"]
    done = next(item for item in payloads if item["type"] == "done")
    assert done["usage"]["total_tokens"] == 20
    usage = client.get(f"/api/workspaces/{workspace_id}/models/usage", headers=headers)
    assert usage.json()["total_tokens"] == 20


def test_streaming_free_only_rejects_non_openrouter_without_provider_fallback(client, monkeypatch):
    account, headers = register(client, "model-stream-free@example.com")
    workspace_id = account["workspace"]["id"]
    connection = create_connection(client, workspace_id, headers)

    async def unexpected_stream(*args, **kwargs):
        raise AssertionError("Invalid free-only request must be rejected before provider access")
        yield {}

    monkeypatch.setattr(model_gateway, "_stream_provider", unexpected_stream)
    response = client.post(
        f"/api/workspaces/{workspace_id}/models/generate-stream",
        headers=headers,
        json={"connection_id": connection["id"], "messages": [{"role": "user", "content": "Hello"}], "free_only": True},
    )
    assert response.status_code == 400
    assert "no paid fallback" in response.json()["detail"]
