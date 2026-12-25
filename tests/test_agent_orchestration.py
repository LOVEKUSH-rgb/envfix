"""Tests for bounded Planner–Executor–Verifier orchestration."""
import sys
from pathlib import Path
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent_orchestration import run_planner_executor_verifier

PLAN = '{"steps":[{"task":"Compare the options","success_criteria":"The comparison covers the requested criteria."}],"risks":["Evidence may be incomplete"]}'
PASS = '{"verdict":"pass","findings":[],"required_changes":[]}'
REVISE = '{"verdict":"revise","findings":["A trade-off is missing"],"required_changes":["Add the missing trade-off"]}'


def test_plan_execute_verify_pipeline_returns_auditable_plan_and_usage():
    calls = []
    def invoke(role, prompt):
        calls.append((role, prompt))
        if role == "planner": return PLAN, 10, 5
        if role == "executor": return "A balanced comparison.", 20, 10
        return PASS, 5, 2
    result = run_planner_executor_verifier("Compare tools", "Compare two developer tools.", {"scope": "local"}, invoke)
    assert [role for role, _ in calls] == ["planner", "executor", "verifier"]
    assert "APPROVED PLAN DATA" in calls[1][1] and "CANDIDATE DELIVERABLE" in calls[2][1]
    assert result["plan"]["steps"][0]["id"] == "step-1"
    assert result["verification"]["status"] == "passed"
    assert result["agents_used"] == 3
    assert result["prompt_tokens"] == 35 and result["completion_tokens"] == 17


def test_verifier_requests_at_most_one_revision():
    calls = []
    def invoke(role, prompt):
        calls.append(role)
        if role == "planner": return PLAN, 1, 1
        if role == "executor": return "Initial answer.", 1, 1
        if role == "verifier": return REVISE, 1, 1
        if role == "executor_revision": return "Revised answer with trade-off.", 2, 1
        return PASS, 1, 1
    result = run_planner_executor_verifier("Compare tools", "Compare two developer tools.", {}, invoke)
    assert calls == ["planner", "executor", "verifier", "executor_revision", "verifier_revision"]
    assert result["verification"]["status"] == "passed" and result["verification"]["revision_used"]
    assert result["agents_used"] == 5


def test_unresolved_verifier_findings_require_human_review():
    def invoke(role, prompt):
        if role == "planner": return PLAN, 1, 1
        if role == "executor": return "Incomplete.", 1, 1
        if role == "verifier": return REVISE, 1, 1
        if role == "executor_revision": return "Still incomplete.", 1, 1
        return REVISE, 1, 1
    result = run_planner_executor_verifier("Compare tools", "Compare two developer tools.", {}, invoke)
    assert result["verification"]["status"] == "needs_review"
    assert result["verification"]["findings"]


def test_invalid_plan_fails_closed():
    with pytest.raises(ValueError, match="steps array"):
        run_planner_executor_verifier("Compare tools", "Compare two developer tools.", {},
                                      lambda role, prompt: ("Not a plan", 1, 1))


def test_malformed_verifier_is_unverified_not_passed():
    def invoke(role, prompt):
        if role == "planner": return PLAN, 1, 1
        if role == "executor": return "Candidate answer.", 1, 1
        return "Looks fine.", 1, 1
    result = run_planner_executor_verifier("Compare tools", "Compare two developer tools.", {}, invoke)
    assert result["verification"]["status"] == "unverified"
