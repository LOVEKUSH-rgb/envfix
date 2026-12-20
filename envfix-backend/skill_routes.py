"""Workspace-scoped skill library APIs.

Imported packages are parsed as inert UTF-8 files. This module never executes
package scripts or treats package instructions as trusted system policy.
"""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db
from skill_packages import MAX_ARCHIVE_BYTES, SkillPackageError, parse_skill_archive

router = APIRouter(prefix="/api/workspaces/{workspace_id}/skills", tags=["skills"])


class SkillEnableRequest(BaseModel):
    acknowledge_untrusted: bool = False


def _require_workspace_member(db: Session, workspace_id: int, user: models.User) -> None:
    member = db.query(models.OrganizationMembership.id).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Workspace not found")


def _get_skill(db: Session, workspace_id: int, skill_id: str) -> models.SkillPackage:
    skill = db.query(models.SkillPackage).filter(
        models.SkillPackage.id == skill_id,
        models.SkillPackage.workspace_id == workspace_id,
    ).first()
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


def _skill_summary(skill: models.SkillPackage, include_files: bool = False) -> dict:
    result = {
        "id": skill.id,
        "workspace_id": skill.workspace_id,
        "created_by_user_id": skill.created_by_user_id,
        "slug": skill.slug,
        "name": skill.name,
        "description": skill.description,
        "version": skill.version,
        "source_filename": skill.source_filename,
        "sha256_digest": skill.sha256_digest,
        "risk_flags": skill.risk_flags_json or [],
        "review_status": skill.review_status,
        "enabled": skill.enabled,
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }
    if include_files:
        result["manifest"] = skill.manifest_json
        result["files"] = skill.files_json
    return result


@router.post("/import", status_code=status.HTTP_201_CREATED)
async def import_skill(
    workspace_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Import a ZIP or .skill archive into the workspace library."""
    _require_workspace_member(db, workspace_id, user)
    filename = (file.filename or "skill.zip").replace("\\", "/").split("/")[-1][:255]
    if not filename.lower().endswith((".zip", ".skill")):
        raise HTTPException(status_code=415, detail="Upload a .zip or .skill package")

    archive_bytes = await file.read(MAX_ARCHIVE_BYTES + 1)
    if len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise HTTPException(status_code=413, detail="Skill archive exceeds the 5 MB upload limit")
    try:
        parsed = parse_skill_archive(archive_bytes)
    except SkillPackageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()

    skill = models.SkillPackage(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        slug=parsed.slug,
        name=parsed.slug.replace("-", " ").title(),
        description=parsed.description,
        version=parsed.version,
        source_filename=filename,
        sha256_digest=parsed.sha256_digest,
        manifest_json=parsed.manifest,
        files_json=parsed.files,
        risk_flags_json=parsed.risk_flags,
        review_status="pending_review",
        enabled=False,
    )
    try:
        db.add(skill)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This skill name and version already exist in the workspace",
        ) from exc
    db.refresh(skill)
    return _skill_summary(skill)


@router.get("")
def list_skills(
    workspace_id: int,
    q: Optional[str] = Query(default=None, max_length=100),
    enabled: Optional[bool] = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    query = db.query(models.SkillPackage).filter(models.SkillPackage.workspace_id == workspace_id)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter(
            models.SkillPackage.name.ilike(pattern)
            | models.SkillPackage.description.ilike(pattern)
            | models.SkillPackage.slug.ilike(pattern)
        )
    if enabled is not None:
        query = query.filter(models.SkillPackage.enabled == enabled)
    skills = query.order_by(models.SkillPackage.created_at.desc()).offset(offset).limit(limit).all()
    return [_skill_summary(skill) for skill in skills]


@router.get("/{skill_id}")
def get_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    return _skill_summary(_get_skill(db, workspace_id, skill_id), include_files=True)


@router.post("/{skill_id}/enable")
def enable_skill(
    workspace_id: int,
    skill_id: str,
    payload: SkillEnableRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    if not payload.acknowledge_untrusted:
        raise HTTPException(
            status_code=400,
            detail="Explicitly acknowledge that imported skill instructions and files are untrusted",
        )
    skill = _get_skill(db, workspace_id, skill_id)
    skill.enabled = True
    skill.review_status = "acknowledged_untrusted"
    db.commit()
    db.refresh(skill)
    return _skill_summary(skill)


@router.post("/{skill_id}/disable")
def disable_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    skill.enabled = False
    skill.review_status = "disabled"
    db.commit()
    db.refresh(skill)
    return _skill_summary(skill)


@router.delete("/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    db.delete(skill)
    db.commit()
    return None
