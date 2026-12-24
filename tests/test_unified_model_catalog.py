"""Tests for unified catalog metadata and trust boundaries."""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from unified_model_catalog import _base_entry, _normalize_live_model


class Connection:
    id = "connection-1"
    label = "test"


def test_unified_catalog_does_not_guess_unknown_capabilities():
    item = _base_entry("groq", "model-x", "Model X", connection=Connection())
    assert item["capabilities"] == {
        "text": True, "vision": None, "tools": None,
        "structured_output": None, "context_length": None,
    }
    assert item["pricing_status"] == "unknown"
    assert item["automatic_free_routing"] is False


def test_unified_catalog_only_marks_openrouter_live_free_variants_verified_free():
    item = _normalize_live_model("openrouter", {
        "id": "provider/model:free", "name": "Model", "context_length": 32768,
    }, Connection())
    assert item["pricing_status"] == "verified_zero_price"
    assert item["free_tier_status"] == "verified_zero_price_free_variant"
    assert item["automatic_free_routing"] is True
    assert item["capabilities"]["context_length"] == 32768


def test_gemini_and_groq_remain_unverified_in_unified_catalog():
    gemini = _normalize_live_model("gemini", {"id": "gemini-flash", "name": "Flash"}, Connection())
    groq = _normalize_live_model("groq", {"id": "llama", "name": "Llama"}, Connection())
    assert gemini["free_tier_status"] == "account_project_eligibility_unverified"
    assert groq["free_tier_status"] == "unknown_account_and_model_pricing"
    assert not gemini["automatic_free_routing"] and not groq["automatic_free_routing"]
