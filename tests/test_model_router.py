"""Tests for deterministic cost-aware model routing."""
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from model_router import (\n    build_quality_profiles, choose_cost_optimized_connection,\n    choose_routed_connection, rank_connections_by_cost,\n)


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



def test_quality_profiles_use_only_successful_valid_scored_results():
    runs = [
        SimpleNamespace(id="run-1", status="completed", results_json=[
            {"connection_id": "a", "case_id": "case-1", "status": "succeeded", "score": 1.0},
            {"connection_id": "a", "case_id": "case-2", "status": "succeeded", "score": 0.5},
            {"connection_id": "b", "case_id": "case-1", "status": "failed", "score": 1.0},
            {"connection_id": "b", "case_id": "case-2", "status": "succeeded", "score": None},
            {"connection_id": "b", "case_id": "case-3", "status": "succeeded", "score": 4.0},
        ]),
        SimpleNamespace(id="run-2", status="partial", results_json=[
            {"connection_id": "a", "case_id": "case-1", "status": "succeeded", "score": 0.5},
        ]),
        SimpleNamespace(id="run-3", status="failed", results_json=[
            {"connection_id": "a", "case_id": "case-3", "status": "succeeded", "score": 1.0},
        ]),
    ]
    profiles = build_quality_profiles(runs)
    assert profiles["a"]["quality_score"] == pytest.approx(2 / 3)
    assert profiles["a"]["sample_count"] == 3
    assert profiles["a"]["distinct_case_count"] == 2
    assert profiles["a"]["eligible"] is True
    assert "b" not in profiles


def test_quality_first_selects_highest_empirical_score_with_cost_tiebreak():
    cheap = connection("a", "groq", "cheap", 1, 1)
    quality = connection("b", "openai", "quality", 5, 5)
    profiles = {
        "a": {"quality_score": 0.7, "sample_count": 5, "distinct_case_count": 3, "eligible": True},
        "b": {"quality_score": 0.95, "sample_count": 4, "distinct_case_count": 3, "eligible": True},
    }
    result = choose_routed_connection(
        [cheap, quality], 1000, 1000, strategy="quality_first", quality_profiles=profiles
    )
    assert result.connection.id == "b"
    assert result.quality_score == 0.95
    assert result.quality_samples == 4


def test_balanced_strategy_trades_quality_against_relative_cost():
    cheap = connection("a", "groq", "cheap", 1, 1)
    expensive = connection("b", "openai", "expensive", 9, 9)
    profiles = {
        "a": {"quality_score": 0.7, "sample_count": 5, "distinct_case_count": 3, "eligible": True},
        "b": {"quality_score": 0.95, "sample_count": 5, "distinct_case_count": 3, "eligible": True},
    }
    result = choose_routed_connection(
        [expensive, cheap], 1000, 1000, strategy="balanced", quality_profiles=profiles
    )
    assert result.connection.id == "a"
    assert result.routing_score is not None


def test_quality_routing_refuses_insufficient_or_missing_evidence():
    cheap = connection("a", "groq", "cheap", 1, 1)
    profiles = {
        "a": {"quality_score": 1.0, "sample_count": 2, "distinct_case_count": 1, "eligible": False},
    }
    with pytest.raises(ValueError, match="at least 3 scored evaluation results"):
        choose_routed_connection(
            [cheap], 100, 100, strategy="quality_first", quality_profiles=profiles
        )


def test_quality_routing_respects_budget_before_quality_ranking():
    cheap = connection("a", "groq", "cheap", 1, 1)
    expensive = connection("b", "openai", "expensive", 100, 100)
    profiles = {
        "a": {"quality_score": 0.6, "sample_count": 5, "distinct_case_count": 3, "eligible": True},
        "b": {"quality_score": 1.0, "sample_count": 5, "distinct_case_count": 3, "eligible": True},
    }
    result = choose_routed_connection(
        [cheap, expensive], 1000, 1000, budget_limit_usd=0.003,
        strategy="quality_first", quality_profiles=profiles,
    )
    assert result.connection.id == "a"
