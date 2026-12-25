"""Typed, bounded validation for visual agent workflow definitions."""
import re
from collections import defaultdict, deque

GRAPH_VERSION = 1
MAX_NODES = 24
MAX_EDGES = 48
NODE_TYPES = {"trigger.manual", "trigger.schedule", "trigger.webhook", "agent.execute", "condition", "approval"}
NODE_ID = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$")

def default_graph():
    return {"version": GRAPH_VERSION, "nodes": [
        {"id": "trigger", "type": "trigger.manual", "label": "Manual trigger", "config": {}},
        {"id": "agent", "type": "agent.execute", "label": "Run agent", "config": {"instruction": "Execute the saved workflow goal."}},
    ], "edges": [{"source": "trigger", "target": "agent", "label": ""}]}

def validate_graph(graph):
    if not isinstance(graph, dict) or set(graph) - {"version", "nodes", "edges"}:
        raise ValueError("Graph must contain only version, nodes and edges.")
    if graph.get("version") != GRAPH_VERSION:
        raise ValueError("Unsupported workflow graph version.")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= MAX_NODES:
        raise ValueError(f"Workflow graph must contain 2-{MAX_NODES} nodes.")
    if not isinstance(edges, list) or not 1 <= len(edges) <= MAX_EDGES:
        raise ValueError(f"Workflow graph must contain 1-{MAX_EDGES} connections.")
    by_id, triggers, agents, clean_nodes = {}, [], [], []
    for node in nodes:
        if not isinstance(node, dict) or set(node) - {"id", "type", "label", "config"}:
            raise ValueError("Each node must contain only id, type, label and config.")
        node_id, kind = node.get("id"), node.get("type")
        label, config = node.get("label"), node.get("config", {})
        if not isinstance(node_id, str) or not NODE_ID.fullmatch(node_id) or node_id in by_id:
            raise ValueError("Node IDs must be unique safe identifiers.")
        if not isinstance(kind, str) or kind not in NODE_TYPES:
            raise ValueError(f"Unsupported workflow node type: {kind}.")
        if not isinstance(label, str) or not label.strip() or len(label) > 100:
            raise ValueError("Node labels must contain 1-100 characters.")
        if not isinstance(config, dict) or len(config) > 8:
            raise ValueError("Node config must be an object with at most 8 fields.")
        for key, value in config.items():
            if not isinstance(key, str) or len(key) > 40 or not isinstance(value, (str, bool, int, float, type(None))):
                raise ValueError("Node config values must be bounded scalar values.")
            if isinstance(value, str) and len(value) > 2000:
                raise ValueError("Node config text cannot exceed 2,000 characters.")
        clean = {"id": node_id, "type": kind, "label": label.strip(), "config": config}
        by_id[node_id] = clean; clean_nodes.append(clean)
        if kind.startswith("trigger."): triggers.append(node_id)
        if kind == "agent.execute": agents.append(node_id)
    if len(triggers) != 1 or not agents:
        raise ValueError("A graph needs exactly one trigger and at least one agent node.")
    adjacency, indegree, pairs, clean_edges = defaultdict(list), {key: 0 for key in by_id}, set(), []
    for edge in edges:
        if not isinstance(edge, dict) or set(edge) - {"source", "target", "label"}:
            raise ValueError("Connections must contain source, target and optional label.")
        source, target = edge.get("source"), edge.get("target")
        if not isinstance(source, str) or not isinstance(target, str) or source not in by_id or target not in by_id or source == target or (source, target) in pairs:
            raise ValueError("Connections must reference distinct existing nodes and be unique.")
        if by_id[target]["type"].startswith("trigger."):
            raise ValueError("Trigger nodes cannot receive connections.")
        label = edge.get("label", "")
        if not isinstance(label, str) or len(label) > 40:
            raise ValueError("Connection labels cannot exceed 40 characters.")
        pairs.add((source, target)); adjacency[source].append(target); indegree[target] += 1
        clean_edges.append({"source": source, "target": target, "label": label})
    queue = deque(key for key, degree in indegree.items() if degree == 0); visited = []
    while queue:
        current = queue.popleft(); visited.append(current)
        for target in adjacency[current]:
            indegree[target] -= 1
            if indegree[target] == 0: queue.append(target)
    if len(visited) != len(by_id):
        raise ValueError("Workflow connections must not contain cycles.")
    reachable, queue = set(), deque([triggers[0]])
    while queue:
        current = queue.popleft()
        if current in reachable: continue
        reachable.add(current); queue.extend(adjacency[current])
    if reachable != set(by_id):
        raise ValueError("Every node must be reachable from the workflow trigger.")
    return {"version": GRAPH_VERSION, "nodes": clean_nodes, "edges": clean_edges}
