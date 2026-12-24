"""Shared runtime enforcement for scoped workspace tool grants."""
from datetime import datetime, timedelta, timezone

import models


class ToolRateLimitExceeded(PermissionError):
    """Raised when a workspace tool grant reaches its rolling 24-hour cap."""


def _aware(value):
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def authorize_workspace_tool_grant(db, workspace_id, user_id, tool_name, task_context=None, arguments=None):
    """Resolve and enforce the task owner's exact grant before any tool work."""
    grant = db.query(models.WorkspaceToolGrant).filter(
        models.WorkspaceToolGrant.workspace_id == workspace_id,
        models.WorkspaceToolGrant.user_id == user_id,
        models.WorkspaceToolGrant.tool_name == tool_name,
        models.WorkspaceToolGrant.is_enabled.is_(True),
    ).first()
    if grant is None:
        raise PermissionError("The user has not enabled this tool in the workspace")
    now = datetime.now(timezone.utc)
    expires_at = _aware(grant.expires_at)
    if expires_at is not None and expires_at <= now:
        raise PermissionError("The workspace tool grant has expired")
    context = task_context if isinstance(task_context, dict) else {}
    args = arguments if isinstance(arguments, dict) else {}
    project_id = context.get("project_id") or args.get("project_id")
    skill_id = context.get("skill_package_id") or args.get("skill_id")
    if grant.project_id and project_id != grant.project_id:
        raise PermissionError("This tool grant is restricted to a different project")
    if grant.skill_package_id and skill_id != grant.skill_package_id:
        raise PermissionError("This tool grant is restricted to a different skill package")
    cap = grant.max_invocations_per_day
    if cap is not None:
        cutoff = now - timedelta(hours=24)
        used = db.query(models.ToolAuditEvent).filter(
            models.ToolAuditEvent.workspace_id == workspace_id,
            models.ToolAuditEvent.actor_user_id == user_id,
            models.ToolAuditEvent.tool_name == tool_name,
            models.ToolAuditEvent.event_type.in_(["agent.tool_invoked", "tool.invoked", "project.agent_changes_staged"]),
            models.ToolAuditEvent.created_at >= cutoff,
        ).count()
        if used >= cap:
            raise ToolRateLimitExceeded("This workspace tool grant reached its rolling 24-hour invocation limit")
    return grant
