"""Tests for authenticated provider catalog normalization and free-tier safety."""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from provider_catalog_routes import _normalize_gemini_models, _normalize_groq_models


def test_gemini_catalog_never_guesses_account_free_tier_eligibility():
    models = _normalize_gemini_models({"models": [
        {"name": "models/gemini-3.8-flash", "displayName": "Gemini Flash", "supportedGenerationMethods": ["generateContent"], "inputTokenLimit": 100000},
        {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
    ]})
    assert {item["id"] for item in models} == {
        "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-3.6-flash"
    }
    assert all(item["free_tier_status"] == "account_project_eligibility_unverified" for item in models)
    assert all(item["account_tier_verified"] is False for item in models)
    assert all(item["automatic_free_routing"] is False for item in models)
    assert models[0]["name"] == "Gemini Flash"


def test_groq_catalog_never_claims_free_pricing_or_automatic_eligibility():
    models = _normalize_groq_models({"data": [
        {"id": "openai/gpt-oss-120b", "owned_by": "OpenAI", "context_window": 131072},
        {"id": "llama-3.1-8b-instant"},
    ]})
    assert len(models) == 2
    assert all(item["free_tier_status"] == "unknown_account_and_model_pricing" for item in models)
    assert all(item["automatic_free_routing"] is False for item in models)
