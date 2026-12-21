"""Deterministic cost-aware model selection for workspace provider connections.

Only workspace-configured prices are used. This module never guesses public
model prices or claims to measure model quality.
"""
from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class RouteEstimate:
    connection: object
    estimated_cost_usd: float
    estimated_input_tokens: int
    estimated_output_tokens: int
    calls: int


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
    # UTF-8 byte count is intentionally used as a conservative token proxy;
    # actual provider usage is recorded after execution.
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
    # ID-first tie-breaking makes the result independent of input ordering
    # and provider naming conventions.
    estimates.sort(key=lambda item: (
        item.estimated_cost_usd,
        str(getattr(item.connection, "id", "")),
        str(getattr(item.connection, "provider", "")),
        str(getattr(item.connection, "default_model", "")),
    ))
    return estimates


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
