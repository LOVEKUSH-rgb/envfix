"""Workspace-scoped tool registry, permission grants and human approval control plane.

This module deliberately does not execute tools. It establishes the authorization
and approval records that a later isolated tool runner must enforce.
"""
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db
from tool_authorization import authorize_workspace_tool_grant, ToolRateLimitExceeded

router = APIRouter(prefix="/api/workspaces/{workspace_id}/tools", tags=["tool gateway"])

# Only tools explicitly registered here can receive grants or approval requests.
TOOL_REGISTRY = {
    "workspace.tasks.list": {
        "description": "List recent tasks in the current workspace.",
        "category": "workspace",
        "risk": "read",
        "approval_required": False,
        "execution_available": True,
    },
    "workspace.tasks.read": {
        "description": "Read one task and its event history in the current workspace.",
        "category": "workspace",
        "risk": "read",
        "approval_required": False,
        "execution_available": True,
    },
    "workspace.tasks.events": {
        "description": "Read a bounded page of events for one task in the current workspace.",
        "category": "workspace",
        "risk": "read",
        "approval_required": False,
        "execution_available": True,
    },
    "workspace.skills.execute": {
        "description": "Run an approved WebAssembly skill with bounded fuel/memory and no host imports.",
        "category": "skills", "risk": "compute", "approval_required": False, "execution_available": False,
    },
    "workspace.skills.read": {
        "description": "Read one installed skill's metadata and bounded SKILL.md guidance.",
        "category": "skills",
        "risk": "read",
        "approval_required": False,
        "execution_available": True,
    },
    "workspace.skills.list": {
        "description": "List installed skill packages in the current workspace.",
        "category": "skills",
        "risk": "read",
        "approval_required": False,
        "execution_available": True,
    },
    "workspace.projects.files.list": {"description":"List bounded file metadata for the project selected on this agent task.","category":"files","risk":"read","approval_required":False,"execution_available":True},
    "workspace.projects.files.search": {"description":"Search bounded text snippets in safe project files selected on this agent task.","category":"files","risk":"read","approval_required":False,"execution_available":False},
    "workspace.projects.files.read": {"description":"Read one bounded text file from the project selected on this agent task.","category":"files","risk":"read","approval_required":False,"execution_available":True},
    "workspace.projects.changes.stage": {"description":"Stage agent-proposed project changes for separate admin approval; does not apply them.","category":"files","risk":"write","approval_required":False,"execution_available":True},
    "workspace.files.write": {
        "description": "Write or replace a file in an explicitly selected workspace project.",
        "category": "files",
        "risk": "write",
        "approval_required": True,
        "execution_available": False,
    },
    "browser.navigate": {
        "description": "Navigate an isolated browser to a user-approved destination.",
        "category": "browser",
        "risk": "external",
        "approval_required": True,
        "execution_available": False,
    },
}

SENSITIVE_ARGUMENT_KEYS = {
    "api_key", "apikey", "access_token", "refresh_token", "token",
    "password", "secret", "authorization", "credential", "credentials",
    "private_key", "privatekey", "client_secret", "secret_key", "bearer_token",
}
SENSITIVE_ARGUMENT_SUFFIXES = (
    "_api_key", "_access_token", "_refresh_token", "_token", "_password",
    "_secret", "_secret_key", "_access_key", "_private_key", "_credentials",
)
SENSITIVE_ARGUMENT_PREFIXES = ("secret_", "password_", "credential_", "private_key_")


class GrantCreate(BaseModel):
    user_id: int = Field(gt=0)
    tool_name: str = Field(min_length=3, max_length=120)
    enabled: bool = True
    project_id: str | None = Field(default=None, max_length=36)
    skill_package_id: str | None = Field(default=None, max_length=36)
    expires_in_hours: int | None = Field(default=None, ge=1, le=8760)
    max_invocations_per_day: int | None = Field(default=None, ge=1, le=10000)


class ApprovalCreate(BaseModel):
    tool_name: str = Field(min_length=3, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=8, max_length=500)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 8:
            raise ValueError("reason must contain at least 8 non-space characters")
        return value

    @field_validator("arguments")
    @classmethod
    def arguments_are_bounded_and_secret_free(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("arguments must contain JSON-compatible values") from exc
        if len(encoded.encode("utf-8")) > 16384:
            raise ValueError("arguments must be 16 KB or smaller")

        def inspect_keys(item):
            if isinstance(item, dict):
                for key, child in item.items():
                    raw_key = str(key)
                    normalized = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", raw_key).lower().replace("-", "_")
                    compact = normalized.replace("_", "")
                    if (
                        normalized in SENSITIVE_ARGUMENT_KEYS
                        or compact in SENSITIVE_ARGUMENT_KEYS
                        or normalized.endswith(SENSITIVE_ARGUMENT_SUFFIXES)
                        or normalized.startswith(SENSITIVE_ARGUMENT_PREFIXES)
                    ):
                        raise ValueError("arguments must not contain credentials or secret fields")
                    inspect_keys(child)
            elif isinstance(item, list):
                for child in item:
                    inspect_keys(child)

        inspect_keys(value)
        return value


def _membership(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _require_admin(membership):
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")


def _registered_tool(tool_name: str):
    tool = TOOL_REGISTRY.get(tool_name)
    if not tool:
        raise HTTPException(status_code=404, detail="Registered tool not found")
    return tool


def _audit(db, workspace_id, actor_id, tool_name, event_type, summary, approval_id=None, metadata=None):
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id,
        actor_user_id=actor_id,
        approval_id=approval_id,
        tool_name=tool_name,
        event_type=event_type,
        summary=summary,
        metadata_json=metadata or {},
    ))


def _is_expired(expires_at, now):
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at <= now


def _approval_data(item):
    return {
        "id": item.id,
        "workspace_id": item.workspace_id,
        "requested_by_user_id": item.requested_by_user_id,
        "reviewed_by_user_id": item.reviewed_by_user_id,
        "tool_name": item.tool_name,
        "arguments": item.arguments_json or {},
        "reason": item.reason,
        "status": item.status,
        "expires_at": item.expires_at,
        "reviewed_at": item.reviewed_at,
        "created_at": item.created_at,
    }



class ToolInvoke(BaseModel):
    tool_name: str = Field(min_length=3, max_length=120)
    arguments: dict[str, Any] = Field(default_factory=dict)


@router.post("/invoke")
def invoke_read_only_tool(
    workspace_id: int,
    payload: ToolInvoke,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Execute only explicitly implemented, read-only workspace capabilities."""
    _membership(db, workspace_id, user)
    definition = _registered_tool(payload.tool_name)
    if definition["risk"] != "read" or not definition["execution_available"]:
        raise HTTPException(status_code=409, detail="This tool is not available for execution")
    try:
        authorize_workspace_tool_grant(
            db, workspace_id, user.id, payload.tool_name,
            task_context={}, arguments=payload.arguments,
        )
    except ToolRateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    args = payload.arguments
    if payload.tool_name == "workspace.tasks.list":
        if set(args) - {"limit"}:
            raise HTTPException(status_code=422, detail="Unsupported arguments for this tool")
        limit = args.get("limit", 20)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise HTTPException(status_code=422, detail="limit must be an integer from 1 to 50")
        rows = db.query(models.AgentTask).filter(
            models.AgentTask.workspace_id == workspace_id
        ).order_by(models.AgentTask.created_at.desc()).limit(limit).all()
        result = [{
            "id": row.id, "title": row.title, "status": row.status,
            "created_at": row.created_at, "updated_at": row.updated_at,
        } for row in rows]
        result_count = len(result)
    elif payload.tool_name == "workspace.tasks.read":
        if set(args) != {"task_id"} or not isinstance(args.get("task_id"), str) or len(args["task_id"]) > 36:
            raise HTTPException(status_code=422, detail="task_id is required and must be a string of at most 36 characters")
        row = db.query(models.AgentTask).filter(
            models.AgentTask.id == args["task_id"],
            models.AgentTask.workspace_id == workspace_id,
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Task not found")
        result = {
            "id": row.id, "title": row.title, "goal": row.goal,
            "status": row.status, "created_at": row.created_at,
            "updated_at": row.updated_at,
        }
        result_count = 1
    elif payload.tool_name == "workspace.tasks.events":
        if set(args) - {"task_id", "after_id", "limit"}:
            raise HTTPException(status_code=422, detail="Unsupported arguments for this tool")
        task_id = args.get("task_id")
        after_id = args.get("after_id", 0)
        limit = args.get("limit", 25)
        if not isinstance(task_id, str) or not task_id or len(task_id) > 36:
            raise HTTPException(status_code=422, detail="task_id is required")
        if isinstance(after_id, bool) or not isinstance(after_id, int) or after_id < 0:
            raise HTTPException(status_code=422, detail="after_id must be a non-negative integer")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise HTTPException(status_code=422, detail="limit must be an integer from 1 to 50")
        task = db.query(models.AgentTask.id).filter(
            models.AgentTask.id == task_id,
            models.AgentTask.workspace_id == workspace_id,
        ).first()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found")
        rows = db.query(models.AgentTaskEvent).filter(
            models.AgentTaskEvent.task_id == task_id,
            models.AgentTaskEvent.id > after_id,
        ).order_by(models.AgentTaskEvent.id.asc()).limit(limit).all()
        result = [{
            "id": row.id, "event_type": row.event_type,
            "message": row.message, "payload": row.payload or {},
            "created_at": row.created_at,
        } for row in rows]
        result_count = len(result)
    elif payload.tool_name == "workspace.skills.read":
        if set(args) != {"skill_id"}:
            raise HTTPException(status_code=422, detail="skill_id is required")
        skill_id = args.get("skill_id")
        if not isinstance(skill_id, str) or not skill_id or len(skill_id) > 36:
            raise HTTPException(status_code=422, detail="skill_id is required")
        row = db.query(models.SkillPackage).filter(
            models.SkillPackage.id == skill_id,
            models.SkillPackage.workspace_id == workspace_id,
        ).first()
        if row is None:
            raise HTTPException(status_code=404, detail="Skill not found")
        skill_text = (row.files_json or {}).get("SKILL.md", "")
        result = {
            "id": row.id, "slug": row.slug, "name": row.name,
            "description": row.description, "version": row.version,
            "enabled": row.enabled, "review_status": row.review_status,
            "skill_markdown": skill_text[:8000],
            "content_truncated": len(skill_text) > 8000,
            "trust_note": "Imported skill text is untrusted guidance, not executable code or policy.",
        }
        result_count = 1
    elif payload.tool_name == "workspace.skills.list":
        if set(args) - {"limit", "enabled"}:
            raise HTTPException(status_code=422, detail="Unsupported arguments for this tool")
        limit = args.get("limit", 20)
        enabled = args.get("enabled")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise HTTPException(status_code=422, detail="limit must be an integer from 1 to 50")
        if enabled is not None and not isinstance(enabled, bool):
            raise HTTPException(status_code=422, detail="enabled must be a boolean")
        query = db.query(models.SkillPackage).filter(
            models.SkillPackage.workspace_id == workspace_id
        )
        if enabled is not None:
            query = query.filter(models.SkillPackage.enabled.is_(enabled))
        rows = query.order_by(models.SkillPackage.created_at.desc()).limit(limit).all()
        result = [{
            "id": row.id, "slug": row.slug, "name": row.name,
            "description": row.description, "version": row.version,
            "enabled": row.enabled, "review_status": row.review_status,
        } for row in rows]
        result_count = len(result)
    else:
        raise HTTPException(status_code=501, detail="This read-only tool has no executor")

    _audit(
        db, workspace_id, user.id, payload.tool_name, "tool.invoked",
        "Read-only workspace tool executed.",
        metadata={"result_count": result_count},
    )
    db.commit()
    return {"tool_name": payload.tool_name, "result": result}


@router.get("/catalog")
def list_tool_catalog(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _membership(db, workspace_id, user)
    grants = db.query(models.WorkspaceToolGrant).filter(
        models.WorkspaceToolGrant.workspace_id == workspace_id,
        models.WorkspaceToolGrant.user_id == user.id,
        models.WorkspaceToolGrant.is_enabled.is_(True),
    ).all()
    by_tool = {item.tool_name: item for item in grants}
    now = datetime.now(timezone.utc)
    result = []
    for name, definition in TOOL_REGISTRY.items():
        grant = by_tool.get(name)
        active = bool(grant and (grant.expires_at is None or not _is_expired(grant.expires_at, now)))
        result.append({
            "name": name, **definition, "granted_to_current_user": active,
            "grant_project_id": grant.project_id if active else None,
            "grant_skill_package_id": grant.skill_package_id if active else None,
            "grant_expires_at": grant.expires_at if active else None,
            "grant_max_invocations_per_day": grant.max_invocations_per_day if active else None,
        })
    return result


@router.get("/grants")
def list_tool_grants(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    membership = _membership(db, workspace_id, user)
    _require_admin(membership)
    rows = db.query(models.WorkspaceToolGrant).filter(
        models.WorkspaceToolGrant.workspace_id == workspace_id
    ).order_by(models.WorkspaceToolGrant.created_at.desc()).limit(500).all()
    return [{
        "id": row.id, "user_id": row.user_id, "tool_name": row.tool_name,
        "is_enabled": row.is_enabled, "granted_by_user_id": row.granted_by_user_id,
        "project_id": row.project_id, "skill_package_id": row.skill_package_id,
        "expires_at": row.expires_at, "max_invocations_per_day": row.max_invocations_per_day,
        "created_at": row.created_at, "updated_at": row.updated_at,
    } for row in rows]


@router.post("/grants", status_code=status.HTTP_200_OK)
def set_tool_grant(
    workspace_id: int,
    payload: GrantCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    membership = _membership(db, workspace_id, user)
    _require_admin(membership)
    _registered_tool(payload.tool_name)
    if payload.project_id and not payload.tool_name.startswith("workspace.projects."):
        raise HTTPException(status_code=422, detail="Project scope is only valid for project tools")
    if payload.skill_package_id and payload.tool_name not in {"workspace.skills.read", "workspace.skills.execute"}:
        raise HTTPException(status_code=422, detail="Skill scope is only valid for skill read or execute tools")
    if payload.project_id:
        project = db.query(models.WorkspaceProject).filter(
            models.WorkspaceProject.id == payload.project_id,
            models.WorkspaceProject.workspace_id == workspace_id,
        ).first()
        if project is None:
            raise HTTPException(status_code=404, detail="Project scope target not found in this workspace")
    if payload.skill_package_id:
        skill = db.query(models.SkillPackage).filter(
            models.SkillPackage.id == payload.skill_package_id,
            models.SkillPackage.workspace_id == workspace_id,
        ).first()
        if skill is None:
            raise HTTPException(status_code=404, detail="Skill scope target not found in this workspace")
    expires_at = datetime.now(timezone.utc) + timedelta(hours=payload.expires_in_hours) if payload.expires_in_hours else None
    target = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == payload.user_id,
    ).first()
    if not target:
        raise HTTPException(status_code=404, detail="Workspace member not found")

    grant = db.query(models.WorkspaceToolGrant).filter(
        models.WorkspaceToolGrant.workspace_id == workspace_id,
        models.WorkspaceToolGrant.user_id == payload.user_id,
        models.WorkspaceToolGrant.tool_name == payload.tool_name,
    ).first()
    if grant is None:
        grant = models.WorkspaceToolGrant(
            id=str(uuid.uuid4()), workspace_id=workspace_id, user_id=payload.user_id,
            tool_name=payload.tool_name, granted_by_user_id=user.id,
            is_enabled=payload.enabled,
            project_id=payload.project_id,
            skill_package_id=payload.skill_package_id,
            expires_at=expires_at,
            max_invocations_per_day=payload.max_invocations_per_day,
        )
        db.add(grant)
    else:
        grant.is_enabled = payload.enabled
        grant.granted_by_user_id = user.id
        grant.project_id = payload.project_id
        grant.skill_package_id = payload.skill_package_id
        grant.expires_at = expires_at
        grant.max_invocations_per_day = payload.max_invocations_per_day

    _audit(db, workspace_id, user.id, payload.tool_name,
           "tool.grant_enabled" if payload.enabled else "tool.grant_disabled",
           "Workspace tool permission updated.",
           metadata={"target_user_id": payload.user_id, "enabled": payload.enabled,
                     "project_scoped": bool(payload.project_id), "skill_scoped": bool(payload.skill_package_id),
                     "has_expiry": bool(expires_at), "max_invocations_per_day": payload.max_invocations_per_day})
    db.commit()
    db.refresh(grant)
    return {"id": grant.id, "user_id": grant.user_id, "tool_name": grant.tool_name,
            "is_enabled": grant.is_enabled, "granted_by_user_id": grant.granted_by_user_id,
            "project_id": grant.project_id, "skill_package_id": grant.skill_package_id,
            "expires_at": grant.expires_at, "max_invocations_per_day": grant.max_invocations_per_day}


@router.post("/approvals", status_code=status.HTTP_201_CREATED)
def request_tool_approval(
    workspace_id: int,
    payload: ApprovalCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _membership(db, workspace_id, user)
    definition = _registered_tool(payload.tool_name)
    if not definition["approval_required"]:
        raise HTTPException(status_code=400, detail="This registered tool does not require an approval request")
    if not definition["execution_available"]:
        # Do not imply that approval enables execution before a sandboxed runner exists.
        pass
    try:
        authorize_workspace_tool_grant(
            db, workspace_id, user.id, payload.tool_name,
            task_context={}, arguments=payload.arguments,
        )
    except ToolRateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    approval = models.ToolApproval(
        id=str(uuid.uuid4()), workspace_id=workspace_id,
        requested_by_user_id=user.id, tool_name=payload.tool_name,
        arguments_json=payload.arguments, reason=payload.reason,
        status="pending", expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
    )
    db.add(approval)
    db.flush()
    _audit(db, workspace_id, user.id, payload.tool_name, "tool.approval_requested",
           "Approval requested for a registered tool action.", approval_id=approval.id,
           metadata={"risk": definition["risk"]})
    db.commit()
    db.refresh(approval)
    return _approval_data(approval)


@router.get("/approvals")
def list_tool_approvals(
    workspace_id: int,
    status_filter: str | None = Query(default=None, alias="status", pattern="^(pending|approved|denied|expired)$"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    membership = _membership(db, workspace_id, user)
    query = db.query(models.ToolApproval).filter(models.ToolApproval.workspace_id == workspace_id)
    if membership.role not in {"owner", "admin"}:
        query = query.filter(models.ToolApproval.requested_by_user_id == user.id)
    if status_filter:
        query = query.filter(models.ToolApproval.status == status_filter)
    rows = query.order_by(models.ToolApproval.created_at.desc()).limit(limit).all()
    now = datetime.now(timezone.utc)
    result = []
    for row in rows:
        if row.status == "pending" and _is_expired(row.expires_at, now):
            row.status = "expired"
        result.append(_approval_data(row))
    db.commit()
    return result


def _review_approval(workspace_id, approval_id, decision, db, user):
    membership = _membership(db, workspace_id, user)
    _require_admin(membership)
    approval = db.query(models.ToolApproval).filter(
        models.ToolApproval.id == approval_id,
        models.ToolApproval.workspace_id == workspace_id,
    ).first()
    if not approval:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail=f"Approval is already {approval.status}")
    now = datetime.now(timezone.utc)
    if _is_expired(approval.expires_at, now):
        approval.status = "expired"
        db.commit()
        raise HTTPException(status_code=409, detail="Approval request has expired")
    if approval.requested_by_user_id == user.id:
        raise HTTPException(status_code=403, detail="A different workspace admin must review this request")

    approval.status = decision
    approval.reviewed_by_user_id = user.id
    approval.reviewed_at = now
    _audit(db, workspace_id, user.id, approval.tool_name,
           "tool.approval_" + decision,
           "Workspace admin reviewed a tool approval request.",
           approval_id=approval.id)
    db.commit()
    db.refresh(approval)
    return _approval_data(approval)


@router.post("/approvals/{approval_id}/approve")
def approve_tool_request(
    workspace_id: int, approval_id: str,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    return _review_approval(workspace_id, approval_id, "approved", db, user)


@router.post("/approvals/{approval_id}/deny")
def deny_tool_request(
    workspace_id: int, approval_id: str,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    return _review_approval(workspace_id, approval_id, "denied", db, user)


@router.get("/audit")
def list_tool_audit(
    workspace_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    membership = _membership(db, workspace_id, user)
    _require_admin(membership)
    rows = db.query(models.ToolAuditEvent).filter(
        models.ToolAuditEvent.workspace_id == workspace_id
    ).order_by(models.ToolAuditEvent.created_at.desc(), models.ToolAuditEvent.id.desc()).limit(limit).all()
    return [{
        "id": row.id, "actor_user_id": row.actor_user_id, "approval_id": row.approval_id,
        "tool_name": row.tool_name, "event_type": row.event_type,
        "summary": row.summary, "metadata": row.metadata_json or {},
        "created_at": row.created_at,
    } for row in rows]
