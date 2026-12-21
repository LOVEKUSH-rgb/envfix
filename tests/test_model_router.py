"""Tests for deterministic cost-aware model routing."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from model_router import choose_cost_optimized_connection, rank_connections_by_cost


def connection(identifier, provider, model, input_rate, output_rate):
    return SimpleNamespace(
        id=identifier, provider=provider, default_model=model,
        input_cost_per_million_usd=input_rate,
        output_cost_per_million_usd=output_rate,
    )


def test_cost_router_selects_lowest_estimated_cost():
    expensive = connection("a", "openai", "large-model", 10, 30)
    affordable = connection("b", "groq", "fast-model", 0.2, 0.5)
    result = choose_cost_optimized_connection([expensive, affordable], 1000, 2048, calls=3)
    assert result.connection.id == "b"
    assert result.calls == 3
    assert result.estimated_input_tokens == 3000
    assert result.estimated_output_tokens == 6144


def test_router_ignores_connections_without_complete_price_data():
    unpriced = connection("a", "openai", "unknown", None, None)
    priced = connection("b", "groq", "known", 1, 2)
    ranked = rank_connections_by_cost([unpriced, priced], 100, 100)
    assert [item.connection.id for item in ranked] == ["b"]


def test_router_filters_candidates_that_exceed_budget():
    cheap = connection("a", "openai", "cheap", 1, 1)
    pricey = connection("b", "anthropic", "pricey", 100, 100)
    # 1,000 estimated input + 1,000 output tokens at $1/M each = $0.002.
    result = choose_cost_optimized_connection([pricey, cheap], 1000, 1000, budget_limit_usd=0.003)
    assert result.connection.id == "a"
    with pytest.raises(ValueError, match="fits the task budget"):
        choose_cost_optimized_connection([pricey], 1000, 1000, budget_limit_usd=0.003)


def test_router_uses_deterministic_tie_breaking():
    second = connection("b", "groq", "same", 1, 1)
    first = connection("a", "openai", "same", 1, 1)
    result = choose_cost_optimized_connection([second, first], 100, 100)
    assert result.connection.id == "a"
