"""Tests for bounded multi-agent orchestration and shared execution budget hooks."""
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agent_orchestration import run_agent_team


def test_team_runs_two_specialists_and_synthesizer_with_shared_findings():
    calls = []

    def invoke(role, prompt):
        calls.append((role, prompt))
        return f"{role} report", 10, 5

    result = run_agent_team("Compare tools", "Compare two developer tools.", {"scope": "local"}, invoke)

    assert [item[0] for item in calls] == ["analyst", "reviewer", "synthesizer"]
    assert "analyst report" in calls[1][1]
    assert "reviewer report" not in calls[2][1]
    assert "analyst report" in calls[2][1]
    assert result["agents_used"] == 3
    assert result["prompt_tokens"] == 30
    assert result["completion_tokens"] == 15
    assert result["content"] == "synthesizer report"


def test_team_enforces_agent_count_bounds():
    with pytest.raises(ValueError, match="max_agents"):
        run_agent_team("Title", "Long enough goal", {}, lambda *_: ("ok", 1, 1), max_agents=1)
    with pytest.raises(ValueError, match="max_agents"):
        run_agent_team("Title", "Long enough goal", {}, lambda *_: ("ok", 1, 1), max_agents=4)


def test_team_stops_if_specialist_fails():
    def invoke(role, prompt):
        if role == "reviewer":
            raise RuntimeError("provider unavailable")
        return "analysis", 1, 1

    with pytest.raises(RuntimeError, match="provider unavailable"):
        run_agent_team("Title", "Long enough goal", {}, invoke)
