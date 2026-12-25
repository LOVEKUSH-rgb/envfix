"""Validation tests for typed visual workflow graphs."""
import sys
from pathlib import Path
import pytest
BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path: sys.path.insert(0, str(BACKEND_DIR))
from workflow_graph import default_graph, validate_graph

def test_default_graph_is_valid():
    graph = validate_graph(default_graph())
    assert [node["type"] for node in graph["nodes"]] == ["trigger.manual", "agent.execute"]

def test_rejects_unknown_types_and_duplicate_ids():
    graph = default_graph(); graph["nodes"][1]["type"] = "shell.execute"
    with pytest.raises(ValueError, match="Unsupported"): validate_graph(graph)
    graph = default_graph(); graph["nodes"][1]["id"] = "trigger"
    with pytest.raises(ValueError, match="unique"): validate_graph(graph)

def test_rejects_cycles_and_unreachable_nodes():
    graph = default_graph()
    graph["nodes"].append({"id":"gate","type":"approval","label":"Review","config":{}})
    graph["edges"].extend([{"source":"agent","target":"gate"},{"source":"gate","target":"agent"}])
    with pytest.raises(ValueError, match="cycles"): validate_graph(graph)
    graph = default_graph(); graph["nodes"].append({"id":"orphan","type":"approval","label":"Approve","config":{}})
    with pytest.raises(ValueError, match="reachable"): validate_graph(graph)

def test_rejects_missing_trigger_or_agent_and_bounds():
    graph = default_graph(); graph["nodes"][0]["type"] = "condition"
    with pytest.raises(ValueError, match="exactly one trigger"): validate_graph(graph)
    graph = default_graph(); graph["nodes"] = graph["nodes"][:1]
    with pytest.raises(ValueError, match="2-24"): validate_graph(graph)

def test_condition_requires_safe_expression_and_labelled_branches():
    graph = {"version":1,"nodes":[{"id":"start","type":"trigger.manual","label":"Start","config":{}},{"id":"agent","type":"agent.execute","label":"Agent","config":{}},{"id":"condition","type":"condition","label":"Check","config":{"expression":'content contains "success"'}},{"id":"yes","type":"agent.execute","label":"Yes","config":{}},{"id":"no","type":"agent.execute","label":"No","config":{}}],"edges":[{"source":"start","target":"agent"},{"source":"agent","target":"condition"},{"source":"condition","target":"yes","label":"true"},{"source":"condition","target":"no","label":"false"}]}
    assert len(validate_graph(graph)["nodes"]) == 5
    graph["edges"][-1]["label"] = ""
    with pytest.raises(ValueError, match="exactly one true and one false"):
        validate_graph(graph)
    graph["edges"][-1]["label"] = "false"
    graph["nodes"][2]["config"]["expression"] = '__import__("os")'
    with pytest.raises(ValueError, match="supported expression"):
        validate_graph(graph)

def test_accepts_typed_linear_graph():
    graph = {"version":1,"nodes":[{"id":"start","type":"trigger.webhook","label":"Webhook","config":{"event_type":"push"}},{"id":"agent","type":"agent.execute","label":"Analyze","config":{"instruction":"Review"}},{"id":"gate","type":"approval","label":"Review gate","config":{}}],"edges":[{"source":"start","target":"agent"},{"source":"agent","target":"gate"}]}
    assert len(validate_graph(graph)["edges"]) == 2

def test_rejects_non_scalar_identifiers_and_nested_config():
    graph = default_graph(); graph["nodes"][1]["type"] = []
    with pytest.raises(ValueError, match="Unsupported"): validate_graph(graph)
    graph = default_graph(); graph["edges"][0]["source"] = []
    with pytest.raises(ValueError, match="Connections"): validate_graph(graph)
    graph = default_graph(); graph["nodes"][1]["config"] = {"nested": {"not": "allowed"}}
    with pytest.raises(ValueError, match="scalar"): validate_graph(graph)
