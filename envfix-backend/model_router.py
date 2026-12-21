"""Evidence-based, deterministic model routing for workspace provider connections.

Prices come only from workspace configuration. Quality signals come only from
successful, scored user-authored evaluation cases. No vendor rankings or
unverified public benchmark scores are used.
"""
from dataclasses import dataclass
from math import isfinite
from typing import Iterable, Optional


MIN_QUALITY_SAMPLES = 3
MIN_QUALITY_CASES = 2
ROUTING_STRATEGIES = {"cost_optimized", "balanced", "quality_first"}


@dataclass(frozen=True)
class RouteEstimate:
    connection: object
    estimated_cost_usd: float
    estimated_input_tokens: int
    estimated_output_tokens: int
    calls: int
    quality_score: Optional[float] = None
    quality_samples: int = 0
    quality_cases: int = 0
    routing_score: Optional[float] = None


def build_quality_profiles(evaluation_runs: Iterable[object]) -> dict[str, dict]:
    """Aggregate recent successful deterministic evaluation scores per connection."""
    buckets: dict[str, dict] = {}
    for run in evaluation_runs:
        if getattr(run, "status", None) not in {"completed", "partial"}:
            continue
        run_id = str(getattr(run, "id", ""))
        for result in (getattr(run, "results_json", None) or []):
            if not isinstance(result, dict) or result.get("status") != "succeeded":
                continue
            connection_id = result.get("connection_id")
            score = result.get("score")
            case_id = result.get("case_id")
            if not connection_id or isinstance(score, bool) or not isinstance(score, (int, float)):
                continue
            score = float(score)
            if not isfinite(score) or score < 0 or score > 1 or not case_id:
                continue
            bucket = buckets.setdefault(str(connection_id), {
                "scores": [], "case_ids": set(), "run_ids": set(),
            })
            bucket["scores"].append(score)
            bucket["case_ids"].add(str(case_id))
            if run_id:
                bucket["run_ids"].add(run_id)

    profiles = {}
    for connection_id, bucket in buckets.items():
        scores = bucket["scores"]
        profiles[connection_id] = {
            "quality_score": sum(scores) / len(scores),
            "sample_count": len(scores),
            "distinct_case_count": len(bucket["case_ids"]),
            "run_count": len(bucket["run_ids"]),
            "eligible": (
                len(scores) >= MIN_QUALITY_SAMPLES
                and len(bucket["case_ids"]) >= MIN_QUALITY_CASES
            ),
        }
    return profiles


def estimate_connection_cost(
    connection: object,
    prompt_bytes: int,
    max_output_tokens: int,
    calls: int = 1,
) -> Optional[RouteEstimate]:
    input_rate = getattr(connection, "input_cost_per_million_usd", None)
    output_rate = getattr(connection, "output_cost_per_million_usd", None)
    if input_rate is None or output_rate is None:
        return None
    if prompt_bytes < 1 or max_output_tokens < 1 or calls < 1:
        raise ValueError("Routing estimate inputs must be positive")
    input_tokens = prompt_bytes * calls
    output_tokens = max_output_tokens * calls
    cost = (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
    return RouteEstimate(
        connection=connection,
        estimated_cost_usd=cost,
        estimated_input_tokens=input_tokens,
        estimated_output_tokens=output_tokens,
        calls=calls,
    )


def rank_connections_by_cost(
    connections: Iterable[object],
    prompt_bytes: int,
    max_output_tokens: int,
    calls: int = 1,
    budget_limit_usd: Optional[float] = None,
) -> list[RouteEstimate]:
    estimates = []
    for connection in connections:
        estimate = estimate_connection_cost(connection, prompt_bytes, max_output_tokens, calls)
        if estimate is None:
            continue
        if budget_limit_usd is not None and estimate.estimated_cost_usd > budget_limit_usd:
            continue
        estimates.append(estimate)
    estimates.sort(key=lambda item: (
        item.estimated_cost_usd,
        str(getattr(item.connection, "id", "")),
        str(getattr(item.connection, "provider", "")),
        str(getattr(item.connection, "default_model", "")),
    ))
    return estimates


def rank_connections_by_strategy(
    connections: Iterable[object],
    prompt_bytes: int,
    max_output_tokens: int,
    calls: int = 1,
    budget_limit_usd: Optional[float] = None,
    strategy: str = "cost_optimized",
    quality_profiles: Optional[dict[str, dict]] = None,
) -> list[RouteEstimate]:
    """Rank candidates by configured cost and, when requested, evaluation evidence."""
    if strategy not in ROUTING_STRATEGIES:
        raise ValueError("Unsupported routing strategy")
    estimates = rank_connections_by_cost(
        connections, prompt_bytes, max_output_tokens, calls, budget_limit_usd
    )
    if strategy == "cost_optimized":
        return estimates

    profiles = quality_profiles or {}
    qualified = []
    for estimate in estimates:
        profile = profiles.get(str(getattr(estimate.connection, "id", "")), {})
        if not profile.get("eligible"):
            continue
        qualified.append(RouteEstimate(
            connection=estimate.connection,
            estimated_cost_usd=estimate.estimated_cost_usd,
            estimated_input_tokens=estimate.estimated_input_tokens,
            estimated_output_tokens=estimate.estimated_output_tokens,
            calls=estimate.calls,
            quality_score=float(profile["quality_score"]),
            quality_samples=int(profile["sample_count"]),
            quality_cases=int(profile["distinct_case_count"]),
        ))
    if not qualified:
        raise ValueError(
            "Quality-aware routing requires at least 3 scored evaluation results "
            "across at least 2 distinct test cases for an eligible priced connection"
        )

    cheapest = min(item.estimated_cost_usd for item in qualified)
    if strategy == "quality_first":
        ranked = [
            RouteEstimate(**{
                **item.__dict__,
                "routing_score": item.quality_score,
            })
            for item in qualified
        ]
        ranked.sort(key=lambda item: (
            -float(item.quality_score or 0),
            item.estimated_cost_usd,
            str(getattr(item.connection, "id", "")),
        ))
        return ranked

    # Balanced utility rewards measured quality while penalizing cost relative
    # to the cheapest evidence-qualified candidate. This is transparent and
    # deterministic; it is not a claim that the score predicts every task.
    ranked = []
    for item in qualified:
        cost_efficiency = cheapest / item.estimated_cost_usd if item.estimated_cost_usd > 0 else 1.0
        utility = (float(item.quality_score or 0) * cost_efficiency) ** 0.5
        ranked.append(RouteEstimate(**{**item.__dict__, "routing_score": utility}))
    ranked.sort(key=lambda item: (
        -float(item.routing_score or 0),
        -float(item.quality_score or 0),
        item.estimated_cost_usd,
        str(getattr(item.connection, "id", "")),
    ))
    return ranked


def choose_cost_optimized_connection(
    connections: Iterable[object],
    prompt_bytes: int,
    max_output_tokens: int,
    calls: int = 1,
    budget_limit_usd: Optional[float] = None,
) -> RouteEstimate:
    ranked = rank_connections_by_cost(
        connections, prompt_bytes, max_output_tokens, calls, budget_limit_usd
    )
    if not ranked:
        if budget_limit_usd is not None:
            raise ValueError("No enabled provider connection with configured prices fits the task budget")
        raise ValueError("Automatic routing requires at least one enabled provider connection with configured input and output prices")
    return ranked[0]


def choose_routed_connection(
    connections: Iterable[object],
    prompt_bytes: int,
    max_output_tokens: int,
    calls: int = 1,
    budget_limit_usd: Optional[float] = None,
    strategy: str = "cost_optimized",
    quality_profiles: Optional[dict[str, dict]] = None,
) -> RouteEstimate:
    ranked = rank_connections_by_strategy(
        connections, prompt_bytes, max_output_tokens, calls,
        budget_limit_usd, strategy, quality_profiles,
    )
    if not ranked:
        if budget_limit_usd is not None:
            raise ValueError("No enabled provider connection with configured prices fits the task budget")
        raise ValueError("Automatic routing requires at least one enabled provider connection with configured input and output prices")
    return ranked[0]
