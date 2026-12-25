"""Workspace-scoped skill library APIs.

Imported packages are parsed as inert UTF-8 files. This module never executes
package scripts or treats package instructions as trusted system policy.
"""
import hashlib
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote
from typing import Optional, Literal

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from tool_authorization import authorize_workspace_tool_grant, ToolRateLimitExceeded
from auth_routes import current_user
from database import get_db
from builtin_skills import BUILTIN_SKILLS, catalog_summary, find_builtin_skill
from skill_evaluation import evaluate_skill_package
from skill_packages import (
    MAX_ARCHIVE_BYTES,
    SkillPackageError,
    parse_skill_archive,
    select_skill_from_repository_archive,
)

router = APIRouter(prefix="/api/workspaces/{workspace_id}/skills", tags=["skills"])
catalog_router = APIRouter(prefix="/api/skills", tags=["skills catalog"])


@catalog_router.get("/catalog")
def list_builtin_catalog(
    q: Optional[str] = Query(default=None, max_length=100),
    category: Optional[str] = Query(default=None, max_length=80),
):
    skills = BUILTIN_SKILLS
    if q:
        term = q.strip().lower()
        skills = [
            skill for skill in skills
            if term in skill["name"].lower()
            or term in skill["description"].lower()
            or term in skill["slug"]
            or any(term in tag.lower() for tag in skill["tags"])
        ]
    if category:
        skills = [skill for skill in skills if skill["category"].lower() == category.strip().lower()]
    return [catalog_summary(skill) for skill in skills]


@catalog_router.get("/catalog/{slug}")
def get_builtin_catalog_skill(slug: str):
    skill = find_builtin_skill(slug)
    if not skill:
        raise HTTPException(status_code=404, detail="Catalog skill not found")
    return {**catalog_summary(skill), "files": skill["files"]}



class SkillEnableRequest(BaseModel):
    acknowledge_untrusted: bool = False


class SkillCapabilityReviewRequest(BaseModel):
    approved_capabilities: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("approved_capabilities")
    @classmethod
    def validate_capabilities(cls, value):
        from skill_packages import SKILL_CAPABILITIES
        if len(set(value)) != len(value) or set(value) - SKILL_CAPABILITIES:
            raise ValueError("Capabilities must be unique names from the supported allowlist")
        return value


class SkillExecuteRequest(BaseModel):
    input: dict = Field(default_factory=dict)
    @field_validator("input")
    @classmethod
    def validate_input(cls, value):
        import json
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("Execution input must be JSON-compatible") from exc
        if len(encoded.encode("utf-8")) > 16 * 1024:
            raise ValueError("Execution input must be 16 KB or smaller")
        sensitive = {"api_key", "apikey", "access_token", "refresh_token", "token", "password", "secret", "authorization", "credential", "private_key"}
        def inspect(item):
            if isinstance(item, dict):
                for key, child in item.items():
                    if str(key).lower().replace("-", "_") in sensitive:
                        raise ValueError("Execution input must not contain credentials or secret fields")
                    inspect(child)
            elif isinstance(item, list):
                for child in item:
                    inspect(child)
        inspect(value)
        return value


class GitHubSkillImportRequest(BaseModel):
    repository: str
    ref: str = "main"
    skill_path: Optional[str] = None

    @field_validator("repository")
    @classmethod
    def validate_repository(cls, value):
        if (
            not isinstance(value, str)
            or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}", value)
            or any(part in {".", ".."} for part in value.split("/"))
        ):
            raise ValueError("repository must be a public GitHub owner/repository path")
        return value

    @field_validator("ref")
    @classmethod
    def validate_ref(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._/-]{1,128}", value) or ".." in value:
            raise ValueError("ref contains unsupported characters")
        return value
class SkillPublishRequest(BaseModel):
    visibility: Literal["private", "workspace", "public"] = "workspace"
    acknowledge_rights: bool = False





def _require_workspace_member(db: Session, workspace_id: int, user: models.User) -> None:
    member = db.query(models.OrganizationMembership.id).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Workspace not found")


def _require_workspace_admin(db: Session, workspace_id: int, user: models.User) -> None:
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")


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
        "source_type": skill.source_type,
        "source_url": skill.source_url,
        "sha256_digest": skill.sha256_digest,
        "risk_flags": skill.risk_flags_json or [],
        "requested_capabilities": (skill.manifest_json or {}).get("capabilities", []) if isinstance(skill.manifest_json, dict) else [],
        "approved_capabilities": skill.approved_capabilities_json or [],
        "capability_review_status": skill.capability_review_status or "not_requested",
        "capability_reviewed_by_user_id": skill.capability_reviewed_by_user_id,
        "capability_reviewed_at": skill.capability_reviewed_at,
        "review_status": skill.review_status,
        "enabled": skill.enabled,
        "created_at": skill.created_at,
        "updated_at": skill.updated_at,
    }
    if include_files:
        result["manifest"] = skill.manifest_json
        result["files"] = skill.files_json
    return result





def _record_skill_event(db, workspace_id, skill_id, actor_user_id, event_type, summary, metadata=None):
    db.add(models.SkillPackageAuditEvent(workspace_id=workspace_id, skill_id=skill_id, actor_user_id=actor_user_id, event_type=event_type, summary=summary[:500], metadata_json=metadata or {}))


def _publication_summary(publication: models.SkillPublication, skill: models.SkillPackage) -> dict:
    manifest = skill.manifest_json if isinstance(skill.manifest_json, dict) else {}
    metadata = manifest.get("metadata", {}) if isinstance(manifest.get("metadata", {}), dict) else {}
    tags = metadata.get("tags", [])
    return {
        "id": publication.id, "skill_id": skill.id, "slug": skill.slug,
        "name": skill.name, "description": skill.description, "version": skill.version,
        "category": metadata.get("category") if isinstance(metadata.get("category"), str) else "General",
        "tags": [tag for tag in tags if isinstance(tag, str)][:20] if isinstance(tags, list) else [],
        "sha256_digest": skill.sha256_digest, "visibility": publication.visibility,
        "status": publication.status, "published_at": publication.published_at,
        "source_type": skill.source_type,
    }


def _published_skill_query(db: Session):
    return db.query(models.SkillPublication, models.SkillPackage).join(
        models.SkillPackage, models.SkillPackage.id == models.SkillPublication.skill_id
    ).filter(models.SkillPublication.status == "published")


@catalog_router.get("/marketplace")
def list_public_marketplace_skills(
    q: Optional[str] = Query(default=None, max_length=100),
    category: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    """Browse explicitly public skill listings; package contents are not returned here."""
    query = _published_skill_query(db).filter(models.SkillPublication.visibility == "public")
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            models.SkillPackage.name.ilike(pattern)
            | models.SkillPackage.description.ilike(pattern)
            | models.SkillPackage.slug.ilike(pattern)
        )
    records = query.order_by(models.SkillPublication.published_at.desc()).limit(1000).all()
    summaries = [_publication_summary(publication, skill) for publication, skill in records]
    if category and category.strip():
        wanted = category.strip().casefold()
        summaries = [item for item in summaries if item["category"].casefold() == wanted]
    return summaries[offset:offset + limit]


@catalog_router.get("/marketplace/{publication_id}")
def get_public_marketplace_skill(publication_id: str, db: Session = Depends(get_db)):
    """Return a bounded, inert SKILL.md preview for a public listing."""
    record = _published_skill_query(db).filter(
        models.SkillPublication.id == publication_id,
        models.SkillPublication.visibility == "public",
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Public marketplace skill not found")
    publication, skill = record
    files = skill.files_json if isinstance(skill.files_json, dict) else {}
    readme = files.get("SKILL.md", "")
    return {
        **_publication_summary(publication, skill),
        "skill_md_preview": readme[:20000] if isinstance(readme, str) else "",
        "preview_truncated": isinstance(readme, str) and len(readme) > 20000,
        "trust_notice": "Publisher-provided content is untrusted. Previewing does not approve, enable, or execute this skill.",
    }


@router.get("/marketplace")
def list_workspace_marketplace_skills(
    workspace_id: int,
    q: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """List public listings plus workspace-shared listings visible to this workspace."""
    _require_workspace_member(db, workspace_id, user)
    query = _published_skill_query(db).filter(or_(
        models.SkillPublication.visibility == "public",
        and_(models.SkillPublication.visibility == "workspace", models.SkillPublication.workspace_id == workspace_id),
    ))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        query = query.filter(
            models.SkillPackage.name.ilike(pattern)
            | models.SkillPackage.description.ilike(pattern)
            | models.SkillPackage.slug.ilike(pattern)
        )
    records = query.order_by(models.SkillPublication.published_at.desc()).limit(1000).all()
    installed_versions = set(db.query(
        models.SkillPackage.slug, models.SkillPackage.version
    ).filter(models.SkillPackage.workspace_id == workspace_id).all())
    summaries = []
    for publication, skill in records:
        item = _publication_summary(publication, skill)
        item["installable"] = (
            publication.workspace_id != workspace_id
            and (skill.slug, skill.version) not in installed_versions
        )
        summaries.append(item)
    return summaries[offset:offset + limit]



@router.get("/marketplace/{publication_id}")
def get_workspace_marketplace_skill(
    workspace_id: int, publication_id: str,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    """Return a bounded inert preview for a listing visible to this workspace."""
    _require_workspace_member(db, workspace_id, user)
    record = _published_skill_query(db).filter(
        models.SkillPublication.id == publication_id,
        or_(
            models.SkillPublication.visibility == "public",
            and_(models.SkillPublication.visibility == "workspace", models.SkillPublication.workspace_id == workspace_id),
            and_(models.SkillPublication.visibility == "private", models.SkillPublication.published_by_user_id == user.id),
            and_(models.SkillPublication.visibility == "private", models.SkillPublication.published_by_user_id == user.id),
        ),
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Shared marketplace skill not found")
    publication, skill = record
    files = skill.files_json if isinstance(skill.files_json, dict) else {}
    readme = files.get("SKILL.md", "")
    return {
        **_publication_summary(publication, skill),
        "skill_md_preview": readme[:20000] if isinstance(readme, str) else "",
        "preview_truncated": isinstance(readme, str) and len(readme) > 20000,
        "trust_notice": "Publisher-provided content is untrusted. Previewing does not approve, enable, or execute this skill.",
    }



@router.post("/{skill_id}/publish", status_code=status.HTTP_201_CREATED)
def publish_workspace_skill(
    workspace_id: int, skill_id: str, payload: SkillPublishRequest,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    """Publish one reviewed active immutable version to its workspace or the public catalog."""
    skill = _get_skill(db, workspace_id, skill_id)
    if payload.visibility == "private":
        membership = db.query(models.OrganizationMembership).filter(
            models.OrganizationMembership.org_id == workspace_id,
            models.OrganizationMembership.user_id == user.id,
        ).first()
        if not membership:
            raise HTTPException(status_code=404, detail="Workspace not found")
        if skill.created_by_user_id != user.id and membership.role not in {"owner", "admin"}:
            raise HTTPException(status_code=403, detail="Only the skill creator or a workspace admin can make it private")
    else:
        _require_workspace_admin(db, workspace_id, user)
    if not skill.enabled or skill.review_status != "acknowledged_untrusted":
        raise HTTPException(status_code=409, detail="Only an explicitly reviewed active version can be shared")
    if skill.risk_flags_json:
        raise HTTPException(status_code=409, detail="High-risk packages cannot be shared")
    if payload.visibility != "private" and not payload.acknowledge_rights:
        raise HTTPException(status_code=400, detail="Confirm that you have the right to share this package with the selected audience")
    files = skill.files_json if isinstance(skill.files_json, dict) else {}
    if not isinstance(files.get("SKILL.md"), str):
        raise HTTPException(status_code=409, detail="A readable SKILL.md is required before sharing")
    publication = db.query(models.SkillPublication).filter(
        models.SkillPublication.skill_id == skill.id,
        models.SkillPublication.workspace_id == workspace_id,
    ).first()
    if publication:
        publication.visibility = payload.visibility
        publication.status = "published"
        publication.published_by_user_id = user.id
        publication.published_at = datetime.now(timezone.utc)
    else:
        publication = models.SkillPublication(
            id=str(uuid.uuid4()), skill_id=skill.id, workspace_id=workspace_id,
            published_by_user_id=user.id, visibility=payload.visibility, status="published",
            published_at=datetime.now(timezone.utc),
        )
        db.add(publication)
    _record_skill_event(
        db, workspace_id, skill.id, user.id, "published",
        f"Shared skill {skill.slug} v{skill.version} to {payload.visibility}",
        {"visibility": payload.visibility, "sha256_digest": skill.sha256_digest,
         "rights_acknowledged": bool(payload.acknowledge_rights)},
    )
    db.commit()
    db.refresh(publication)
    return _publication_summary(publication, skill)


@router.delete("/{skill_id}/publish")
def unpublish_workspace_skill(
    workspace_id: int, skill_id: str,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    """Withdraw a marketplace listing without changing the immutable skill package."""
    skill = _get_skill(db, workspace_id, skill_id)
    publication = db.query(models.SkillPublication).filter(
        models.SkillPublication.skill_id == skill.id,
        models.SkillPublication.workspace_id == workspace_id,
        models.SkillPublication.status == "published",
    ).first()
    if not publication:
        raise HTTPException(status_code=404, detail="Published skill listing not found")
    if publication.visibility == "private":
        membership = db.query(models.OrganizationMembership).filter(
            models.OrganizationMembership.org_id == workspace_id,
            models.OrganizationMembership.user_id == user.id,
        ).first()
        if not membership:
            raise HTTPException(status_code=404, detail="Workspace not found")
        if skill.created_by_user_id != user.id and membership.role not in {"owner", "admin"}:
            raise HTTPException(status_code=403, detail="Only the skill creator or a workspace admin can withdraw this private listing")
    else:
        _require_workspace_admin(db, workspace_id, user)
    if not publication:
        raise HTTPException(status_code=404, detail="Published skill listing not found")
    publication.status = "withdrawn"
    _record_skill_event(
        db, workspace_id, skill.id, user.id, "unpublished",
        f"Withdrew shared listing for {skill.slug} v{skill.version}",
        {"publication_id": publication.id, "visibility": publication.visibility},
    )
    db.commit()
    return {"status": "withdrawn", "publication_id": publication.id, "skill_id": skill.id}


@router.post("/install/marketplace/{publication_id}", status_code=status.HTTP_201_CREATED)
def install_marketplace_skill(
    workspace_id: int, publication_id: str,
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    """Copy a shared immutable version into a workspace, always disabled and unapproved."""
    _require_workspace_member(db, workspace_id, user)
    record = _published_skill_query(db).filter(
        models.SkillPublication.id == publication_id,
        or_(models.SkillPublication.visibility == "public", models.SkillPublication.workspace_id == workspace_id),
    ).first()
    if not record:
        raise HTTPException(status_code=404, detail="Shared marketplace skill not found")
    publication, source = record
    if source.workspace_id == workspace_id:
        raise HTTPException(status_code=409, detail="This skill version already belongs to the selected workspace")
    clone = models.SkillPackage(
        id=str(uuid.uuid4()), workspace_id=workspace_id, created_by_user_id=user.id,
        slug=source.slug, name=source.name, description=source.description, version=source.version,
        source_filename=source.source_filename, source_type="marketplace", source_url=source.source_url,
        sha256_digest=source.sha256_digest, manifest_json=source.manifest_json, files_json=source.files_json,
        risk_flags_json=source.risk_flags_json or [], approved_capabilities_json=[],
        capability_review_status="not_requested", capability_reviewed_by_user_id=None,
        capability_reviewed_at=None, review_status="pending_review", enabled=False,
    )
    try:
        db.add(clone)
        db.flush()
        _record_skill_event(
            db, workspace_id, clone.id, user.id, "marketplace_installed",
            f"Installed shared skill {clone.slug} v{clone.version} for review",
            {"publication_id": publication.id, "source_workspace_id": source.workspace_id,
             "source_skill_id": source.id, "sha256_digest": source.sha256_digest,
             "visibility": publication.visibility},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This skill version is already installed in the workspace") from exc
    db.refresh(clone)
    return _skill_summary(clone)



@router.post("/install/{slug}", status_code=status.HTTP_201_CREATED)
def install_builtin_skill(
    workspace_id: int,
    slug: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Copy a curated built-in skill into a workspace, disabled by default."""
    _require_workspace_member(db, workspace_id, user)
    builtin = find_builtin_skill(slug)
    if not builtin:
        raise HTTPException(status_code=404, detail="Catalog skill not found")

    files = builtin["files"]
    digest = hashlib.sha256()
    for path, text in sorted(files.items()):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(text.encode("utf-8"))
        digest.update(b"\0")

    manifest = {
        "name": builtin["slug"],
        "description": builtin["description"],
        "metadata": {
            "version": builtin["version"],
            "category": builtin["category"],
            "tags": builtin["tags"],
        },
    }
    skill = models.SkillPackage(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        slug=builtin["slug"],
        name=builtin["name"],
        description=builtin["description"],
        version=builtin["version"],
        source_filename=f"envfix-builtin-{builtin['slug']}.skill",
        source_type="builtin",
        source_url=None,
        sha256_digest=digest.hexdigest(),
        manifest_json=manifest,
        files_json=files,
        risk_flags_json=[],
        review_status="pending_review",
        enabled=False,
    )
    try:
        db.add(skill)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This built-in skill is already installed") from exc
    db.refresh(skill)
    return _skill_summary(skill)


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

    try:
        archive_bytes = await file.read(MAX_ARCHIVE_BYTES + 1)
        if len(archive_bytes) > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=413, detail="Skill archive exceeds the 5 MB upload limit")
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
        source_type="upload",
        source_url=None,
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



@router.post("/import/github", status_code=status.HTTP_201_CREATED)
async def import_skill_from_github(
    workspace_id: int,
    payload: GitHubSkillImportRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Import one skill directory from a public GitHub repository."""
    _require_workspace_member(db, workspace_id, user)
    owner, repository_name = payload.repository.split("/", 1)
    archive_url = f"https://api.github.com/repos/{owner}/{repository_name}/zipball/{payload.ref}"
    archive_buffer = bytearray()
    allowed_hosts = {"api.github.com", "codeload.github.com", "github.com"}
    current_url = archive_url
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20.0),
            follow_redirects=False,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "EnvFix-Skill-Importer",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        ) as client:
            for redirect_number in range(4):
                async with client.stream("GET", current_url) as response:
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location or redirect_number == 3:
                            raise HTTPException(status_code=502, detail="GitHub returned an invalid archive redirect")
                        next_url = response.url.join(location)
                        if next_url.scheme != "https" or next_url.host not in allowed_hosts:
                            raise HTTPException(status_code=502, detail="GitHub archive redirected to an unsupported host")
                        current_url = str(next_url)
                        continue
                    if response.status_code == 404:
                        raise HTTPException(status_code=404, detail="Public GitHub repository or ref not found")
                    if response.status_code == 403:
                        raise HTTPException(status_code=429, detail="GitHub rate limit or access restriction reached")
                    if response.status_code >= 400:
                        raise HTTPException(status_code=502, detail="GitHub could not provide the repository archive")
                    if response.url.host not in allowed_hosts:
                        raise HTTPException(status_code=502, detail="GitHub archive came from an unsupported host")
                    content_length = response.headers.get("content-length")
                    if content_length:
                        try:
                            if int(content_length) > MAX_ARCHIVE_BYTES:
                                raise HTTPException(status_code=413, detail="GitHub repository archive exceeds the 5 MB limit")
                        except ValueError:
                            raise HTTPException(status_code=502, detail="GitHub returned an invalid content length")
                    async for chunk in response.aiter_bytes():
                        archive_buffer.extend(chunk)
                        if len(archive_buffer) > MAX_ARCHIVE_BYTES:
                            raise HTTPException(status_code=413, detail="GitHub repository archive exceeds the 5 MB limit")
                    break
            else:
                raise HTTPException(status_code=502, detail="Too many GitHub archive redirects")
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not reach GitHub to import this skill") from exc

    try:
        selected_archive = select_skill_from_repository_archive(
            bytes(archive_buffer),
            payload.skill_path,
        )
        parsed = parse_skill_archive(selected_archive)
    except SkillPackageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    skill = models.SkillPackage(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        slug=parsed.slug,
        name=parsed.slug.replace("-", " ").title(),
        description=parsed.description,
        version=parsed.version,
        source_filename=f"{owner}-{repository_name}-{parsed.slug}.skill",
        source_type="github",
        source_url=(
            f"https://github.com/{owner}/{repository_name}/tree/{quote(payload.ref, safe='/')}"
            + (f"/{quote(payload.skill_path.strip('/'), safe='/')}" if payload.skill_path else "")
        ),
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
    if not skills:
        return []
    skill_ids = [skill.id for skill in skills]
    publications = db.query(models.SkillPublication).filter(models.SkillPublication.skill_id.in_(skill_ids)).all()
    by_skill = {publication.skill_id: publication for publication in publications}
    summaries = []
    for skill in skills:
        summary = _skill_summary(skill)
        publication = by_skill.get(skill.id)
        if publication:
            summary["publication"] = {
                "id": publication.id, "visibility": publication.visibility,
                "status": publication.status, "published_at": publication.published_at,
            }
        summaries.append(summary)
    return summaries


@router.get("/audit")
def list_skill_audit(workspace_id: int, limit: int = Query(default=100, ge=1, le=200), db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """List workspace skill lifecycle receipts, including events for deleted versions."""
    _require_workspace_member(db, workspace_id, user)
    events = db.query(models.SkillPackageAuditEvent).filter(models.SkillPackageAuditEvent.workspace_id == workspace_id).order_by(models.SkillPackageAuditEvent.created_at.desc()).limit(limit).all()
    return [{"id": event.id, "skill_id": event.skill_id, "actor_user_id": event.actor_user_id, "event_type": event.event_type, "summary": event.summary, "metadata": event.metadata_json or {}, "created_at": event.created_at} for event in events]

@router.get("/{skill_id}/evaluation")
def evaluate_workspace_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Return deterministic quality findings; evaluation never changes trust or permissions."""
    _require_workspace_member(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    return evaluate_skill_package(skill)


@router.post("/{skill_id}/execute")
def execute_skill_wasm(workspace_id: int, skill_id: str, payload: SkillExecuteRequest, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Run an approved, enabled, import-free WebAssembly module."""
    _require_workspace_member(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    manifest = skill.manifest_json if isinstance(skill.manifest_json, dict) else {}
    runtime = manifest.get("runtime")
    if not skill.enabled or skill.risk_flags_json:
        raise HTTPException(status_code=409, detail="Skill must be enabled and have no high-risk review flags")
    if not isinstance(runtime, dict) or runtime.get("type") != "wasm":
        raise HTTPException(status_code=409, detail="This skill version does not declare a WebAssembly runtime")
    if "workspace.skills.execute" not in manifest.get("capabilities", []):
        raise HTTPException(status_code=403, detail="This skill did not request WebAssembly execution capability")
    if "workspace.skills.execute" not in (skill.approved_capabilities_json or []):
        raise HTTPException(status_code=403, detail="A workspace admin has not approved WebAssembly execution for this skill version")
    try:
        authorize_workspace_tool_grant(
            db,
            workspace_id,
            user.id,
            "workspace.skills.execute",
            task_context={"skill_package_id": skill_id},
            arguments={},
        )
    except ToolRateLimitExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    # Record the invocation before running the module so failed or expensive
    # attempts also consume the grant's daily allowance.
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id,
        actor_user_id=user.id,
        tool_name="workspace.skills.execute",
        event_type="tool.invoked",
        summary="Approved WebAssembly skill execution requested.",
        metadata_json={"skill_id": skill.id, "runtime": "wasm"},
    ))
    db.commit()

    import base64
    from skill_wasm_runtime import WASM_STORAGE_PREFIX, SkillWasmError, execute_wasm_module
    stored = (skill.files_json or {}).get(runtime.get("entrypoint")) if isinstance(skill.files_json, dict) else None
    if not isinstance(stored, str) or not stored.startswith(WASM_STORAGE_PREFIX):
        raise HTTPException(status_code=422, detail="The immutable skill package has no valid WebAssembly module")
    try:
        module_bytes = base64.b64decode(stored[len(WASM_STORAGE_PREFIX):], validate=True)
        result = execute_wasm_module(module_bytes, payload.input)
    except (ValueError, SkillWasmError) as exc:
        _record_skill_event(db, workspace_id, skill.id, user.id, "execution_failed", "WebAssembly skill execution failed.", {"runtime": "wasm", "error_type": type(exc).__name__})
        db.commit()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    _record_skill_event(db, workspace_id, skill.id, user.id, "execution_succeeded", "WebAssembly skill execution completed.", {"runtime": "wasm", "input_bytes": len(__import__("json").dumps(payload.input, ensure_ascii=False).encode("utf-8")), "output_keys": sorted(result.keys())[:32]})
    db.commit()
    return {"skill_id": skill.id, "version": skill.version, "runtime": "wasm", "result": result, "limits": {"fuel": 2000000, "memory_bytes": 16777216, "input_bytes": 16384, "output_bytes": 16384, "host_imports": "none"}}


@router.get("/{skill_id}")
def get_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    return _skill_summary(_get_skill(db, workspace_id, skill_id), include_files=True)


@router.post("/{skill_id}/versions", status_code=status.HTTP_201_CREATED)
async def create_skill_version(workspace_id: int, skill_id: str, file: UploadFile = File(...), db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Create a new immutable version; existing package content is never overwritten."""
    _require_workspace_admin(db, workspace_id, user)
    current = _get_skill(db, workspace_id, skill_id)
    filename = (file.filename or "skill.zip").split("/")[-1][:255]
    if not filename.lower().endswith((".zip", ".skill")):
        raise HTTPException(status_code=415, detail="Upload a .zip or .skill package")
    try:
        archive_bytes = await file.read(MAX_ARCHIVE_BYTES + 1)
        if len(archive_bytes) > MAX_ARCHIVE_BYTES:
            raise HTTPException(status_code=413, detail="Skill archive exceeds the 5 MB upload limit")
        parsed = parse_skill_archive(archive_bytes)
    except SkillPackageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        await file.close()
    if parsed.slug != current.slug:
        raise HTTPException(status_code=422, detail="A new version must keep the existing skill slug")
    if parsed.version == current.version:
        raise HTTPException(status_code=409, detail="This skill version already exists")
    version = models.SkillPackage(id=str(uuid.uuid4()), workspace_id=workspace_id, created_by_user_id=user.id, slug=parsed.slug, name=current.name, description=parsed.description, version=parsed.version, source_filename=filename, source_type="upload", source_url=current.source_url, sha256_digest=parsed.sha256_digest, manifest_json=parsed.manifest, files_json=parsed.files, risk_flags_json=parsed.risk_flags, review_status="pending_review", enabled=False)
    try:
        db.add(version)
        db.flush()
        _record_skill_event(db, workspace_id, version.id, user.id, "version_created", f"Created skill version {version.version}", {"slug": version.slug, "version": version.version, "sha256_digest": version.sha256_digest})
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="This skill name and version already exist in the workspace") from exc
    db.refresh(version)
    return _skill_summary(version)


@router.get("/{skill_id}/history")
def skill_history(workspace_id: int, skill_id: str, limit: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _require_workspace_member(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    versions = db.query(models.SkillPackage).filter(models.SkillPackage.workspace_id == workspace_id, models.SkillPackage.slug == skill.slug).order_by(models.SkillPackage.created_at.desc()).limit(limit).all()
    events = db.query(models.SkillPackageAuditEvent).filter(models.SkillPackageAuditEvent.workspace_id == workspace_id, models.SkillPackageAuditEvent.skill_id.in_([item.id for item in versions])).order_by(models.SkillPackageAuditEvent.created_at.desc()).limit(limit).all()
    return {"slug": skill.slug, "versions": [_skill_summary(item) for item in versions], "events": [{"id": event.id, "skill_id": event.skill_id, "actor_user_id": event.actor_user_id, "event_type": event.event_type, "summary": event.summary, "metadata": event.metadata_json or {}, "created_at": event.created_at} for event in events]}

@router.post("/{skill_id}/capabilities/review")
def review_skill_capabilities(workspace_id: int, skill_id: str, payload: SkillCapabilityReviewRequest, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Approve a subset of allowlisted requests for this immutable skill version."""
    _require_workspace_admin(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    requested = (skill.manifest_json or {}).get("capabilities", []) if isinstance(skill.manifest_json, dict) else []
    if not requested:
        raise HTTPException(status_code=400, detail="This skill does not request any supported capabilities")
    approved = payload.approved_capabilities
    if not set(approved).issubset(set(requested)):
        raise HTTPException(status_code=422, detail="You can approve only capabilities declared by this skill version")
    from datetime import datetime, timezone
    skill.approved_capabilities_json = approved
    skill.capability_review_status = "denied" if not approved else ("approved" if set(approved) == set(requested) else "partially_approved")
    skill.capability_reviewed_by_user_id = user.id
    skill.capability_reviewed_at = datetime.now(timezone.utc)
    _record_skill_event(db, workspace_id, skill.id, user.id, "capabilities_reviewed", f"Reviewed requested capabilities for {skill.slug}", {"requested": requested, "approved": approved, "status": skill.capability_review_status})
    db.commit()
    db.refresh(skill)
    return _skill_summary(skill)


@router.post("/{skill_id}/enable")
def enable_skill(
    workspace_id: int,
    skill_id: str,
    payload: SkillEnableRequest,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Activate one immutable version; activating an older version is a safe rollback."""
    _require_workspace_admin(db, workspace_id, user)
    if not payload.acknowledge_untrusted:
        raise HTTPException(
            status_code=400,
            detail="Explicitly acknowledge that imported skill instructions and files are untrusted",
        )
    skill = _get_skill(db, workspace_id, skill_id)
    if skill.risk_flags_json:
        raise HTTPException(
            status_code=409,
            detail="This package contains high-risk instruction indicators. Remove or revise the flagged content and re-import it before enabling.",
        )

    # Serialize activations for this workspace on databases that support row
    # locks. A partial unique index below is the final cross-process invariant.
    db.query(models.Organization.id).filter(
        models.Organization.id == workspace_id
    ).with_for_update().first()

    active_siblings = db.query(models.SkillPackage).filter(
        models.SkillPackage.workspace_id == workspace_id,
        models.SkillPackage.slug == skill.slug,
        models.SkillPackage.enabled.is_(True),
        models.SkillPackage.id != skill.id,
    ).order_by(models.SkillPackage.created_at.desc(), models.SkillPackage.id.desc()).all()

    if active_siblings:
        # Execute the deactivation UPDATE before setting the target active so
        # the partial unique index is respected on both SQLite and PostgreSQL.
        db.query(models.SkillPackage).filter(
            models.SkillPackage.workspace_id == workspace_id,
            models.SkillPackage.slug == skill.slug,
            models.SkillPackage.enabled.is_(True),
            models.SkillPackage.id != skill.id,
        ).update(
            {"enabled": False, "review_status": "disabled"},
            synchronize_session=False,
        )
        for previous in active_siblings:
            _record_skill_event(
                db, workspace_id, previous.id, user.id,
                "deactivated_for_version_activation",
                f"Deactivated {previous.slug} v{previous.version} after another version was activated",
                {"version": previous.version, "activated_skill_id": skill.id, "activated_version": skill.version},
            )

    skill.enabled = True
    skill.review_status = "acknowledged_untrusted"
    _record_skill_event(
        db, workspace_id, skill.id, user.id, "enabled",
        f"Activated skill {skill.slug} v{skill.version}",
        {
            "version": skill.version,
            "activation_type": "version_switch" if active_siblings else "initial_activation",
            "deactivated_skill_ids": [previous.id for previous in active_siblings],
        },
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Another skill version was activated concurrently. Refresh the skill list and retry.",
        ) from exc
    db.refresh(skill)
    return _skill_summary(skill)


@router.post("/{skill_id}/disable")
def disable_skill(
    workspace_id: int,
    skill_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    skill.enabled = False
    skill.review_status = "disabled"
    _record_skill_event(db, workspace_id, skill.id, user.id, "disabled", f"Disabled skill {skill.slug}", {"version": skill.version})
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
    _require_workspace_admin(db, workspace_id, user)
    skill = _get_skill(db, workspace_id, skill_id)
    _record_skill_event(db, workspace_id, skill.id, user.id, "deleted", f"Deleted skill {skill.slug}", {"version": skill.version})
    db.delete(skill)
    db.commit()
    return None
