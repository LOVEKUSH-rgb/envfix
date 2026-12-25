"""Regression tests for provider model ID matching."""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from provider_routes import _provider_model_is_available


def test_openrouter_model_matching_preserves_vendor_namespace():
    model_id = "google/gemma-4-26b-a4b-it:free"
    assert _provider_model_is_available("openrouter", model_id, [model_id])
    assert not _provider_model_is_available(
        "openrouter",
        model_id,
        ["other/gemma-4-26b-a4b-it:free"],
    )


def test_gemini_model_matching_normalizes_models_prefix():
    assert _provider_model_is_available(
        "gemini",
        "gemini-3.8-flash",
        ["models/gemini-3.8-flash"],
    )


def test_other_provider_model_matching_uses_exact_ids():
    assert _provider_model_is_available("openai", "gpt-example", ["gpt-example"])
    assert not _provider_model_is_available("groq", "model-a", ["model-b"])
