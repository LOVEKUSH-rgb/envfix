"""Tests for the public free-model catalog normalization."""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from free_model_routes import _normalize_free_models  # noqa: E402


def test_catalog_returns_only_models_with_zero_input_and_output_prices():
    payload = {"data": [
        {"id": "free/model-a:free", "name": "Free Model A", "context_length": 8192,
         "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "paid/model-b:free", "name": "Paid Model B",
         "pricing": {"prompt": "0.000001", "completion": "0"}},
        {"id": "unknown/model-c:free", "pricing": {"prompt": "0", "completion": None}},
        {"id": "free/model-d:free", "pricing": {"prompt": "0.0", "completion": "0.00"}},
    ]}
    models = _normalize_free_models(payload)
    assert [item["id"] for item in models] == ["free/model-a:free", "free/model-d:free"]
    assert all(item["is_free"] is True for item in models)
    assert models[0]["context_length"] == 8192


def test_catalog_rejects_malformed_payload_and_ignores_bad_entries():
    import pytest

    with pytest.raises(ValueError):
        _normalize_free_models({"models": []})
    assert _normalize_free_models({"data": ["not-an-object", {"id": "", "pricing": {
        "prompt": "0", "completion": "0"
    }}]}) == []
