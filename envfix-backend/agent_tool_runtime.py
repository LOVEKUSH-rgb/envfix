"""Bounded, permission-checked read-only tools for queued AI agents."""
from typing import Any

import models


READ_ONLY_AGENT_TOOLS = {
    "workspace.tasks.list",
    "workspace.tasks.read",
    "workspace.skills.list",
}


def invoke_agent_read_tool(db, workspace_id: int, user_id: int, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Execute one registered read-only tool as the task owner, never as the worker."""
    if tool_name not in READ_ONLY_AGENT_TOOLS:
        raise ValueError("Tool is not in the agent's read-only allowlist")
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object")

    grant = db.query(models.WorkspaceToolGrant).filter(
        models.WorkspaceToolGrant.workspace_id == workspace_id,
        models.WorkspaceToolGrant.user_id == user_id,
        models.WorkspaceToolGrant.tool_name == tool_name,
        models.WorkspaceToolGrant.is_enabled.is_(True),
    ).first()
    if grant is None:
        raise PermissionError("The task creator has not enabled this tool in the workspace")

    result = []
    if tool_name == "workspace.tasks.list":
        if set(arguments) - {"limit"}:
            raise ValueError("Unsupported arguments")
        limit = arguments.get("limit", 20)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("limit must be an integer from 1 to 50")
        rows = db.query(models.AgentTask).filter(
            models.AgentTask.workspace_id == workspace_id
        ).order_by(models.AgentTask.created_at.desc()).limit(limit).all()
        result = [{"id": row.id, "title": row.title, "status": row.status} for row in rows]
    elif tool_name == "workspace.tasks.read":
        task_id = arguments.get("task_id")
        if set(arguments) != {"task_id"} or not isinstance(task_id, str) or len(task_id) > 36:
            raise ValueError("task_id is required")
        row = db.query(models.AgentTask).filter(
            models.AgentTask.id == task_id,
            models.AgentTask.workspace_id == workspace_id,
        ).first()
        if row is None:
            raise ValueError("Task not found in this workspace")
        result = {"id": row.id, "title": row.title, "goal": row.goal, "status": row.status}
    else:
        if set(arguments) - {"limit", "enabled"}:
            raise ValueError("Unsupported arguments")
        limit = arguments.get("limit", 20)
        enabled = arguments.get("enabled")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("limit must be an integer from 1 to 50")
        if enabled is not None and not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        query = db.query(models.SkillPackage).filter(models.SkillPackage.workspace_id == workspace_id)
        if enabled is not None:
            query = query.filter(models.SkillPackage.enabled.is_(enabled))
        rows = query.order_by(models.SkillPackage.created_at.desc()).limit(limit).all()
        result = [{"id": row.id, "slug": row.slug, "name": row.name, "description": row.description, "enabled": row.enabled} for row in rows]

    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id,
        actor_user_id=user_id,
        tool_name=tool_name,
        event_type="agent.tool_invoked",
        summary="AI agent executed a granted read-only workspace tool.",
        metadata_json={"result_count": len(result) if isinstance(result, list) else 1},
    ))
    db.commit()
    return result
