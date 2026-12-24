"""Database-backed project files with staged, two-person-approved changes.

Project file contents are inert text. This module never executes scripts, runs shell
commands, or writes to the host filesystem.
"""
import difflib
import hashlib
import uuid
from datetime import datetime, timezone
from pathlib import PurePosixPath
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/projects", tags=["project workspace"])
MAX_FILE_BYTES = 128 * 1024
MAX_CHANGE_FILES = 20
MAX_CHANGE_BYTES = 512 * 1024
BLOCKED_NAMES = {".env", ".env.local", ".env.production", "id_rsa", "id_ed25519", "credentials.json", "secrets.json"}


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Project name must contain at least two characters")
        return value


class FileChange(BaseModel):
    path: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=MAX_FILE_BYTES)
    expected_version: int = Field(ge=0)


class ChangeRequestCreate(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    reason: str = Field(min_length=8, max_length=500)
    changes: list[FileChange] = Field(min_length=1, max_length=MAX_CHANGE_FILES)

    @field_validator("title", "reason")
    @classmethod
    def clean_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Value cannot be blank")
        return value


class RollbackRequest(BaseModel):
    revision_id: str = Field(min_length=1, max_length=36)
    reason: str = Field(min_length=8, max_length=500)


def _member(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _admin(membership):
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")


def _project(db: Session, workspace_id: int, project_id: str):
    project = db.query(models.WorkspaceProject).filter(
        models.WorkspaceProject.id == project_id,
        models.WorkspaceProject.workspace_id == workspace_id,
    ).first()
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _safe_path(path: str) -> str:
    normalized = path.strip().replace("\\", "/")
    parsed = PurePosixPath(normalized)
    if (not normalized or normalized.startswith("/") or
            any(part in {"", ".", ".."} for part in normalized.split("/")) or
            len(normalized) > 240 or parsed.is_absolute()):
        raise HTTPException(status_code=422, detail="File path must be a safe relative project path")
    if any(part.lower() in BLOCKED_NAMES or part.lower().startswith(".env.") for part in parsed.parts):
        raise HTTPException(status_code=422, detail="Credential and environment files cannot be stored in the project workspace")
    if any(ord(char) < 32 for char in normalized):
        raise HTTPException(status_code=422, detail="File path contains control characters")
    return normalized


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def search_project_files(db: Session, project_id: str, query: str, limit: int = 20) -> list[dict[str, Any]]:
    """Search bounded, inert project text and return small line snippets."""
    if not isinstance(query, str) or not 2 <= len(query.strip()) <= 120:
        raise ValueError("query must contain 2-120 characters")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")
    needle = query.strip().casefold()
    rows = db.query(models.WorkspaceProjectFile).filter(
        models.WorkspaceProjectFile.project_id == project_id
    ).order_by(models.WorkspaceProjectFile.path.asc()).limit(500).all()
    matches: list[dict[str, Any]] = []
    scanned_bytes = 0
    for row in rows:
        try:
            safe = _safe_path(row.path)
        except HTTPException:
            continue
        content = row.content[:MAX_FILE_BYTES]
        scanned_bytes += len(content.encode("utf-8"))
        if scanned_bytes > 2 * 1024 * 1024:
            break
        for line_number, line in enumerate(content.splitlines(), start=1):
            index = line.casefold().find(needle)
            if index < 0:
                continue
            start = max(0, index - 100)
            end = min(len(line), index + len(needle) + 100)
            matches.append({"path": safe, "line_number": line_number, "version": row.version, "snippet": line[start:end]})
            if len(matches) >= limit:
                return matches
    return matches


def _change_data(item):
    changes = item.changes_json or []
    return {
        "id": item.id, "project_id": item.project_id, "workspace_id": item.workspace_id,
        "requested_by_user_id": item.requested_by_user_id,
        "reviewed_by_user_id": item.reviewed_by_user_id, "title": item.title,
        "reason": item.reason, "status": item.status,
        "changes": [{
            "path": change["path"], "expected_version": change["expected_version"],
            "new_sha256": change["sha256"], "content_bytes": len(change["content"].encode("utf-8")),
        } for change in changes],
        "created_at": item.created_at, "reviewed_at": item.reviewed_at,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(workspace_id: int, payload: ProjectCreate, db: Session = Depends(get_db),
                   user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    project = models.WorkspaceProject(
        id=str(uuid.uuid4()), workspace_id=workspace_id, created_by_user_id=user.id,
        name=payload.name, description=payload.description.strip(),
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return {"id": project.id, "workspace_id": project.workspace_id, "name": project.name,
            "description": project.description, "created_at": project.created_at}


@router.get("")
def list_projects(workspace_id: int, db: Session = Depends(get_db),
                  user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    rows = db.query(models.WorkspaceProject).filter(
        models.WorkspaceProject.workspace_id == workspace_id
    ).order_by(models.WorkspaceProject.updated_at.desc()).limit(100).all()
    return [{"id": row.id, "name": row.name, "description": row.description,
             "created_at": row.created_at, "updated_at": row.updated_at} for row in rows]


@router.get("/{project_id}")
def get_project(workspace_id: int, project_id: str, db: Session = Depends(get_db),
                user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    project = _project(db, workspace_id, project_id)
    count = db.query(models.WorkspaceProjectFile).filter(
        models.WorkspaceProjectFile.project_id == project_id
    ).count()
    return {"id": project.id, "name": project.name, "description": project.description,
            "file_count": count, "created_at": project.created_at, "updated_at": project.updated_at}


@router.get("/{project_id}/files")
def list_project_files(workspace_id: int, project_id: str, db: Session = Depends(get_db),
                       user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    rows = db.query(models.WorkspaceProjectFile).filter(
        models.WorkspaceProjectFile.project_id == project_id
    ).order_by(models.WorkspaceProjectFile.path.asc()).limit(500).all()
    return [{"id": row.id, "path": row.path, "version": row.version,
             "sha256": row.sha256_digest, "size_bytes": len(row.content.encode("utf-8")),
             "updated_at": row.updated_at} for row in rows]


@router.get("/{project_id}/files/search")
def search_project_file_contents(workspace_id: int, project_id: str,
                                 q: str = Query(min_length=2, max_length=120),
                                 limit: int = Query(default=20, ge=1, le=20),
                                 db: Session = Depends(get_db),
                                 user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    return {"query": q.strip(), "results": search_project_files(db, project_id, q, limit)}


@router.get("/{project_id}/files/revisions")
def list_file_revisions(workspace_id: int, project_id: str, path: str = Query(min_length=1, max_length=240),
                        limit: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    safe = _safe_path(path)
    rows = db.query(models.WorkspaceProjectRevision).filter(
        models.WorkspaceProjectRevision.project_id == project_id,
        models.WorkspaceProjectRevision.path == safe,
    ).order_by(models.WorkspaceProjectRevision.version.desc()).limit(limit).all()
    return [{"id": row.id, "version": row.version, "sha256": row.sha256_digest,
             "created_by_user_id": row.created_by_user_id, "change_request_id": row.change_request_id,
             "created_at": row.created_at} for row in rows]


@router.get("/{project_id}/files/{file_path:path}")
def read_project_file(workspace_id: int, project_id: str, file_path: str, db: Session = Depends(get_db),
                      user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    safe = _safe_path(file_path)
    row = db.query(models.WorkspaceProjectFile).filter(
        models.WorkspaceProjectFile.project_id == project_id,
        models.WorkspaceProjectFile.path == safe,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Project file not found")
    return {"id": row.id, "path": row.path, "content": row.content, "version": row.version,
            "sha256": row.sha256_digest, "updated_at": row.updated_at}


@router.post("/{project_id}/change-requests", status_code=status.HTTP_201_CREATED)
def create_change_request(workspace_id: int, project_id: str, payload: ChangeRequestCreate,
                          db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    seen = set()
    changes = []
    total_bytes = 0
    for change in payload.changes:
        path = _safe_path(change.path)
        if path in seen:
            raise HTTPException(status_code=422, detail="A change request cannot contain the same path twice")
        seen.add(path)
        size = len(change.content.encode("utf-8"))
        if size > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail=f"{path} exceeds the 128 KB per-file limit")
        total_bytes += size
        current = db.query(models.WorkspaceProjectFile).filter(
            models.WorkspaceProjectFile.project_id == project_id,
            models.WorkspaceProjectFile.path == path,
        ).first()
        current_version = current.version if current else 0
        if change.expected_version != current_version:
            raise HTTPException(status_code=409, detail=f"Version conflict for {path}; refresh the file before proposing changes")
        changes.append({"path": path, "content": change.content, "expected_version": change.expected_version,
                        "sha256": _digest(change.content)})
    if total_bytes > MAX_CHANGE_BYTES:
        raise HTTPException(status_code=413, detail="A change request is limited to 512 KB total content")

    item = models.WorkspaceChangeRequest(
        id=str(uuid.uuid4()), project_id=project_id, workspace_id=workspace_id,
        requested_by_user_id=user.id, title=payload.title, reason=payload.reason,
        changes_json=changes, status="pending",
    )
    db.add(item)
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id, actor_user_id=user.id, tool_name="workspace.files.write",
        event_type="project.change_requested", summary="Project file changes staged for approval.",
        metadata_json={"project_id": project_id, "change_request_id": item.id, "file_count": len(changes)},
    ))
    db.commit()
    db.refresh(item)
    return _change_data(item)


@router.get("/{project_id}/change-requests/{request_id}")
def get_change_request_detail(workspace_id: int, project_id: str, request_id: str,
                              db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Return a review-only before/after view; never expose staged contents in list responses."""
    membership = _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    item = db.query(models.WorkspaceChangeRequest).filter(
        models.WorkspaceChangeRequest.id == request_id,
        models.WorkspaceChangeRequest.project_id == project_id,
        models.WorkspaceChangeRequest.workspace_id == workspace_id,
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Change request not found")
    if membership.role not in {"owner", "admin"} and item.requested_by_user_id != user.id:
        raise HTTPException(status_code=404, detail="Change request not found")

    details = []
    for change in item.changes_json or []:
        path = _safe_path(change.get("path", ""))
        current = db.query(models.WorkspaceProjectFile).filter(
            models.WorkspaceProjectFile.project_id == project_id,
            models.WorkspaceProjectFile.path == path,
        ).first()
        before = current.content if current else ""
        after = change.get("content", "")
        diff = "".join(difflib.unified_diff(
            before.splitlines(keepends=True), after.splitlines(keepends=True),
            fromfile=f"a/{path}" if current else "/dev/null",
            tofile=f"b/{path}",
            n=3,
        ))
        details.append({
            "path": path,
            "expected_version": change.get("expected_version", 0),
            "current_version": current.version if current else 0,
            "before": before,
            "after": after,
            "diff": diff[:MAX_CHANGE_BYTES * 2],
            "new_sha256": change.get("sha256"),
        })
    return {"request": _change_data(item), "files": details}


@router.get("/{project_id}/change-requests")
def list_change_requests(workspace_id: int, project_id: str,
                         status_filter: str | None = Query(default=None, alias="status",
                             pattern="^(pending|applied|rejected|conflict)$"),
                         limit: int = Query(default=50, ge=1, le=100),
                         db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    query = db.query(models.WorkspaceChangeRequest).filter(
        models.WorkspaceChangeRequest.project_id == project_id,
        models.WorkspaceChangeRequest.workspace_id == workspace_id,
    )
    if membership.role not in {"owner", "admin"}:
        query = query.filter(models.WorkspaceChangeRequest.requested_by_user_id == user.id)
    if status_filter:
        query = query.filter(models.WorkspaceChangeRequest.status == status_filter)
    rows = query.order_by(models.WorkspaceChangeRequest.created_at.desc()).limit(limit).all()
    return [_change_data(row) for row in rows]


@router.post("/{project_id}/change-requests/{request_id}/approve")
def approve_change_request(workspace_id: int, project_id: str, request_id: str,
                           db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _member(db, workspace_id, user)
    _admin(membership)
    _project(db, workspace_id, project_id)
    item = db.query(models.WorkspaceChangeRequest).filter(
        models.WorkspaceChangeRequest.id == request_id,
        models.WorkspaceChangeRequest.project_id == project_id,
        models.WorkspaceChangeRequest.workspace_id == workspace_id,
    ).with_for_update().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Change request not found")
    if item.requested_by_user_id == user.id:
        raise HTTPException(status_code=403, detail="The requester cannot approve their own change request")
    if item.status != "pending":
        raise HTTPException(status_code=409, detail="Only pending change requests can be approved")

    prepared = []
    for change in item.changes_json:
        current = db.query(models.WorkspaceProjectFile).filter(
            models.WorkspaceProjectFile.project_id == project_id,
            models.WorkspaceProjectFile.path == change["path"],
        ).with_for_update().first()
        version = current.version if current else 0
        if version != change["expected_version"]:
            raise HTTPException(status_code=409, detail=f"Version conflict for {change['path']}; request a fresh change")
        prepared.append((change, current))

    now = datetime.now(timezone.utc)
    for change, current in prepared:
        if current is None:
            current = models.WorkspaceProjectFile(
                id=str(uuid.uuid4()), project_id=project_id, path=change["path"],
                content=change["content"], sha256_digest=change["sha256"], version=1,
                updated_by_user_id=item.requested_by_user_id,
            )
            db.add(current)
            db.flush()
        else:
            current.content = change["content"]
            current.sha256_digest = change["sha256"]
            current.version += 1
            current.updated_by_user_id = item.requested_by_user_id
        db.add(models.WorkspaceProjectRevision(
            id=str(uuid.uuid4()), project_id=project_id, file_id=current.id,
            version=current.version, path=current.path, content=current.content,
            sha256_digest=current.sha256_digest, change_request_id=item.id,
            created_by_user_id=item.requested_by_user_id,
        ))
    item.status = "applied"
    item.reviewed_by_user_id = user.id
    item.reviewed_at = now
    if item.task_id:
        db.add(models.AgentTaskEvent(task_id=item.task_id, actor_user_id=user.id, event_type="project.change_applied", message="Workspace administrator approved and applied the staged project changes.", payload={"project_id":project_id,"change_request_id":item.id,"title":item.title,"files":[change["path"] for change in item.changes_json],"file_count":len(prepared),"status":"applied","reviewed_by_user_id":user.id}))
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id, actor_user_id=user.id, tool_name="workspace.files.write",
        event_type="project.change_applied", summary="Approved project file changes were applied.",
        metadata_json={"project_id": project_id, "change_request_id": item.id,
                       "file_count": len(prepared), "requested_by_user_id": item.requested_by_user_id},
    ))
    db.commit()
    db.refresh(item)
    return _change_data(item)


@router.post("/{project_id}/change-requests/{request_id}/reject")
def reject_change_request(workspace_id: int, project_id: str, request_id: str,
                          db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _member(db, workspace_id, user)
    _admin(membership)
    _project(db, workspace_id, project_id)
    item = db.query(models.WorkspaceChangeRequest).filter(
        models.WorkspaceChangeRequest.id == request_id,
        models.WorkspaceChangeRequest.project_id == project_id,
        models.WorkspaceChangeRequest.workspace_id == workspace_id,
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Change request not found")
    if item.requested_by_user_id == user.id:
        raise HTTPException(status_code=403, detail="The requester cannot reject their own change request")
    if item.status != "pending":
        raise HTTPException(status_code=409, detail="Only pending change requests can be rejected")
    item.status = "rejected"
    item.reviewed_by_user_id = user.id
    item.reviewed_at = datetime.now(timezone.utc)
    if item.task_id:
        db.add(models.AgentTaskEvent(task_id=item.task_id, actor_user_id=user.id, event_type="project.change_rejected", message="Workspace administrator rejected the staged project changes.", payload={"project_id":project_id,"change_request_id":item.id,"title":item.title,"files":[change["path"] for change in item.changes_json],"file_count":len(item.changes_json),"status":"rejected","reviewed_by_user_id":user.id}))
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id, actor_user_id=user.id, tool_name="workspace.files.write",
        event_type="project.change_rejected", summary="Project file changes were rejected.",
        metadata_json={"project_id": project_id, "change_request_id": item.id},
    ))
    db.commit()
    db.refresh(item)
    return _change_data(item)


@router.post("/{project_id}/rollback", status_code=status.HTTP_201_CREATED)
def request_rollback(workspace_id: int, project_id: str, payload: RollbackRequest,
                     db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _member(db, workspace_id, user)
    _project(db, workspace_id, project_id)
    revision = db.query(models.WorkspaceProjectRevision).filter(
        models.WorkspaceProjectRevision.id == payload.revision_id,
        models.WorkspaceProjectRevision.project_id == project_id,
    ).first()
    if revision is None:
        raise HTTPException(status_code=404, detail="File revision not found")
    current = db.query(models.WorkspaceProjectFile).filter(
        models.WorkspaceProjectFile.id == revision.file_id,
        models.WorkspaceProjectFile.project_id == project_id,
    ).first()
    if current is None:
        raise HTTPException(status_code=404, detail="Current project file not found")
    change = {"path": current.path, "content": revision.content, "expected_version": current.version,
              "sha256": revision.sha256_digest}
    item = models.WorkspaceChangeRequest(
        id=str(uuid.uuid4()), project_id=project_id, workspace_id=workspace_id,
        requested_by_user_id=user.id, title=f"Rollback {current.path} to version {revision.version}",
        reason=payload.reason.strip(), changes_json=[change], status="pending",
    )
    db.add(item)
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id, actor_user_id=user.id, tool_name="workspace.files.write",
        event_type="project.rollback_requested", summary="A project file rollback was staged for approval.",
        metadata_json={"project_id": project_id, "change_request_id": item.id,
                       "path": current.path, "target_version": revision.version},
    ))
    db.commit()
    db.refresh(item)
    return _change_data(item)
