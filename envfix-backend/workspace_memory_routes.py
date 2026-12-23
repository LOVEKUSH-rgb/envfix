"""Explicit, workspace-scoped memory entries with provenance and lifecycle controls."""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/memory", tags=["workspace memory"])
CATEGORIES = {"general", "project", "decision", "preference", "constraint", "fact", "reference"}


class MemoryCreate(BaseModel):
    title: str = Field(min_length=2, max_length=160)
    content: str = Field(min_length=1, max_length=12000)
    category: str = "general"
    tags: list[str] = Field(default_factory=list, max_length=20)
    source_type: str = Field(default="user", max_length=32)
    source_reference: Optional[str] = Field(default=None, max_length=500)
    confidence: float = Field(default=1.0, ge=0, le=1)
    pinned: bool = False

    @field_validator("title", "content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("value must not be blank")
        return value.strip()

    @field_validator("category")
    @classmethod
    def valid_category(cls, value):
        if value not in CATEGORIES:
            raise ValueError("unsupported memory category")
        return value

    @field_validator("tags")
    @classmethod
    def valid_tags(cls, values):
        cleaned = [tag.strip().lower() for tag in values]
        if any(not tag or len(tag) > 40 for tag in cleaned) or len(set(cleaned)) != len(cleaned):
            raise ValueError("tags must be unique, non-empty, and at most 40 characters")
        return cleaned


class MemoryUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=160)
    content: Optional[str] = Field(default=None, min_length=1, max_length=12000)
    category: Optional[str] = None
    tags: Optional[list[str]] = Field(default=None, max_length=20)
    source_type: Optional[str] = Field(default=None, max_length=32)
    source_reference: Optional[str] = Field(default=None, max_length=500)
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    pinned: Optional[bool] = None

    @field_validator("title", "content")
    @classmethod
    def nonblank_optional(cls, value):
        if value is not None and not value.strip():
            raise ValueError("value must not be blank")
        return value.strip() if value is not None else value

    @field_validator("category")
    @classmethod
    def valid_category_optional(cls, value):
        if value is not None and value not in CATEGORIES:
            raise ValueError("unsupported memory category")
        return value


class MemoryResponse(BaseModel):
    id: str
    workspace_id: int
    created_by_user_id: Optional[int]
    updated_by_user_id: Optional[int]
    title: str
    content: str
    category: str
    tags: list[str]
    source_type: str
    source_reference: Optional[str]
    confidence: float
    pinned: bool
    archived_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    model_config = ConfigDict(from_attributes=True)


def _membership(db, workspace_id, user):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _get_entry(db, workspace_id, memory_id):
    entry = db.query(models.WorkspaceMemoryEntry).filter(
        models.WorkspaceMemoryEntry.id == memory_id,
        models.WorkspaceMemoryEntry.workspace_id == workspace_id,
    ).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Memory entry not found")
    return entry


def _can_edit(entry, membership, user):
    if membership.role not in {"owner", "admin"} and entry.created_by_user_id != user.id:
        raise HTTPException(status_code=403, detail="Only the author or a workspace admin can modify this memory")


@router.post("", response_model=MemoryResponse, status_code=201)
def create_memory(workspace_id: int, payload: MemoryCreate, db: Session = Depends(get_db),
                  user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    entry = models.WorkspaceMemoryEntry(
        id=str(uuid.uuid4()), workspace_id=workspace_id, created_by_user_id=user.id,
        updated_by_user_id=user.id, title=payload.title, content=payload.content,
        category=payload.category, tags_json=payload.tags, source_type=payload.source_type,
        source_reference=payload.source_reference, confidence=payload.confidence, pinned=payload.pinned,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return {**entry.__dict__, "tags": entry.tags_json or []}


@router.get("", response_model=list[MemoryResponse])
def list_memory(workspace_id: int, q: Optional[str] = Query(default=None, max_length=200),
                category: Optional[str] = None, include_archived: bool = False,
                limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
                db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    query = db.query(models.WorkspaceMemoryEntry).filter(models.WorkspaceMemoryEntry.workspace_id == workspace_id)
    if not include_archived:
        query = query.filter(models.WorkspaceMemoryEntry.archived_at.is_(None))
    if category:
        if category not in CATEGORIES:
            raise HTTPException(status_code=400, detail="Unsupported memory category")
        query = query.filter(models.WorkspaceMemoryEntry.category == category)
    if q:
        pattern = "%" + q.strip().replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(models.WorkspaceMemoryEntry.title.ilike(pattern) | models.WorkspaceMemoryEntry.content.ilike(pattern))
    entries = query.order_by(models.WorkspaceMemoryEntry.pinned.desc(),
                             models.WorkspaceMemoryEntry.updated_at.desc()).offset(offset).limit(limit).all()
    return [{**entry.__dict__, "tags": entry.tags_json or []} for entry in entries]


@router.get("/{memory_id}", response_model=MemoryResponse)
def read_memory(workspace_id: int, memory_id: str, db: Session = Depends(get_db),
                user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    entry = _get_entry(db, workspace_id, memory_id)
    return {**entry.__dict__, "tags": entry.tags_json or []}


@router.patch("/{memory_id}", response_model=MemoryResponse)
def update_memory(workspace_id: int, memory_id: str, payload: MemoryUpdate,
                  db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    entry = _get_entry(db, workspace_id, memory_id)
    _can_edit(entry, membership, user)
    values = payload.model_dump(exclude_unset=True)
    if "tags" in values and values["tags"] is not None:
        values["tags"] = [tag.strip().lower() for tag in values["tags"]]
        if any(not tag or len(tag) > 40 for tag in values["tags"]) or len(set(values["tags"])) != len(values["tags"]):
            raise HTTPException(status_code=422, detail="Tags must be unique, non-empty, and at most 40 characters")
    for key, value in values.items():
        setattr(entry, "tags_json" if key == "tags" else key, value)
    entry.updated_by_user_id = user.id
    db.commit()
    db.refresh(entry)
    return {**entry.__dict__, "tags": entry.tags_json or []}


@router.post("/{memory_id}/archive", response_model=MemoryResponse)
def archive_memory(workspace_id: int, memory_id: str, db: Session = Depends(get_db),
                   user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    entry = _get_entry(db, workspace_id, memory_id)
    _can_edit(entry, membership, user)
    entry.archived_at = entry.archived_at or datetime.now(timezone.utc)
    entry.updated_by_user_id = user.id
    db.commit()
    db.refresh(entry)
    return {**entry.__dict__, "tags": entry.tags_json or []}


@router.post("/{memory_id}/restore", response_model=MemoryResponse)
def restore_memory(workspace_id: int, memory_id: str, db: Session = Depends(get_db),
                   user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    entry = _get_entry(db, workspace_id, memory_id)
    _can_edit(entry, membership, user)
    entry.archived_at = None
    entry.updated_by_user_id = user.id
    db.commit()
    db.refresh(entry)
    return {**entry.__dict__, "tags": entry.tags_json or []}


@router.delete("/{memory_id}", status_code=204)
def delete_memory(workspace_id: int, memory_id: str, db: Session = Depends(get_db),
                  user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    entry = _get_entry(db, workspace_id, memory_id)
    _can_edit(entry, membership, user)
    db.delete(entry)
    db.commit()
    return None
