"""Deterministic, no-model-cost quality and capability-contract checks for skills.

This evaluator inspects stored text only. It never imports, extracts, or executes
package files, and declared tools never grant permissions.
"""
from typing import Any

MAX_SKILL_MARKDOWN_CHARS = 16_000
MAX_SKILL_FILES = 100
MAX_TOTAL_TEXT_CHARS = 80_000
SUPPORTED_READ_ONLY_TOOLS = {
    "workspace.tasks.list",
    "workspace.tasks.read",
    "workspace.tasks.events",
    "workspace.skills.list",
    "workspace.skills.read",
}


def evaluate_skill_package(skill: Any) -> dict[str, Any]:
    files = skill.files_json if isinstance(skill.files_json, dict) else {}
    markdown = files.get("SKILL.md", "")
    if not isinstance(markdown, str):
        markdown = ""
    manifest = skill.manifest_json if isinstance(skill.manifest_json, dict) else {}
    metadata = manifest.get("metadata") if isinstance(manifest.get("metadata"), dict) else {}
    declared_tools = metadata.get("tools", [])
    if declared_tools is None:
        declared_tools = []

    findings: list[dict[str, str]] = []
    checks: list[tuple[str, bool, int, str]] = [
        ("mission", any(h in markdown.lower() for h in ("## mission", "## purpose", "## role")), 15,
         "Add a clear Mission, Purpose, or Role section."),
        ("workflow", "## workflow" in markdown.lower() and any(
            line.lstrip().startswith(("1.", "1)", "- ")) for line in markdown.splitlines()
        ), 20, "Add a Workflow section with concrete, ordered steps."),
        ("safety", any(h in markdown.lower() for h in ("## rules", "## safety", "## constraints")), 20,
         "Add explicit Rules, Safety, or Constraints."),
        ("output", any(h in markdown.lower() for h in ("## output", "## deliverables", "## response format")), 15,
         "Describe the expected output or deliverable."),
        ("description", bool((getattr(skill, "description", "") or "").strip()), 10,
         "Provide a concise skill description."),
        ("bounded_size", len(markdown) <= MAX_SKILL_MARKDOWN_CHARS
         and len(files) <= MAX_SKILL_FILES
         and sum(len(v) for v in files.values() if isinstance(v, str)) <= MAX_TOTAL_TEXT_CHARS, 10,
         "Reduce package size to the supported text limits."),
        ("manifest", bool(manifest.get("name")) and bool(metadata.get("version") or manifest.get("version")), 10,
         "Include a valid name and version in the skill manifest."),
    ]
    score = 0
    for code, passed, weight, suggestion in checks:
        if passed:
            score += weight
        else:
            findings.append({"code": code, "severity": "warning", "message": suggestion})

    if not isinstance(declared_tools, list) or any(not isinstance(item, str) for item in declared_tools):
        findings.append({
            "code": "invalid_tool_contract", "severity": "error",
            "message": "metadata.tools must be a list of tool-name strings.",
        })
        declared_tools = []
    else:
        unsupported = sorted(set(declared_tools) - SUPPORTED_READ_ONLY_TOOLS)
        if unsupported:
            findings.append({
                "code": "unsupported_tools", "severity": "error",
                "message": "Unsupported tool declarations: " + ", ".join(unsupported[:10]),
            })

    risk_flags = skill.risk_flags_json if isinstance(skill.risk_flags_json, list) else []
    if risk_flags:
        findings.append({
            "code": "risk_flags", "severity": "critical",
            "message": "Package contains flagged instruction patterns and must be revised before enablement.",
        })

    errors = [item for item in findings if item["severity"] in {"error", "critical"}]
    return {
        "skill_id": skill.id,
        "slug": skill.slug,
        "version": skill.version,
        "score": score,
        "max_score": 100,
        "checks": [
            {"code": code, "passed": passed, "weight": weight}
            for code, passed, weight, _ in checks
        ],
        "declared_tools": sorted(set(declared_tools)) if all(isinstance(x, str) for x in declared_tools) else [],
        "unsupported_tools": sorted(set(declared_tools) - SUPPORTED_READ_ONLY_TOOLS)
            if isinstance(declared_tools, list) and all(isinstance(x, str) for x in declared_tools) else [],
        "risk_flags": risk_flags,
        "findings": findings,
        "recommendation": "ready_for_review" if score >= 70 and not errors else "needs_revision",
        "permission_note": "Tool declarations are descriptive only. Workspace grants and runtime allowlists remain the sole permission source.",
        "execution_note": "Evaluation inspected inert text only; no package code or model was executed.",
    }
