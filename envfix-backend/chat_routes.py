"""Persistent, user-owned workspace conversations for the EnvFix AI workspace."""
import uuid
import csv
import hashlib
import io
import zipfile
import xml.etree.ElementTree as ET
from pathlib import PurePath
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/chat", tags=["workspace chat"])


def _membership(db: Session, workspace_id: int, user: models.User):
    member = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not member:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return member


def _conversation(db: Session, workspace_id: int, conversation_id: str, user: models.User):
    row = db.query(models.WorkspaceConversation).filter(
        models.WorkspaceConversation.id == conversation_id,
        models.WorkspaceConversation.workspace_id == workspace_id,
        models.WorkspaceConversation.created_by_user_id == user.id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return row


class ConversationCreate(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=120)
    model_source: Literal["cloud", "local"]
    model: str = Field(min_length=1, max_length=120)
    connection_id: Optional[str] = Field(default=None, min_length=36, max_length=36)
    local_agent_id: Optional[str] = Field(default=None, min_length=36, max_length=36)

    @field_validator("title", "model")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value

    @model_validator(mode="after")
    def require_matching_source(self):
        if self.model_source == "cloud" and (not self.connection_id or self.local_agent_id):
            raise ValueError("Cloud conversations require a provider connection only")
        if self.model_source == "local" and (not self.local_agent_id or self.connection_id):
            raise ValueError("Local conversations require a paired local agent only")
        return self


class MessageCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=64000)
    provider: Optional[str] = Field(default=None, max_length=40)
    model: Optional[str] = Field(default=None, max_length=120)
    usage: Optional[dict] = None

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message cannot be blank")
        return value


def _message_response(row):
    return {
        "id": row.id,
        "sequence": row.sequence,
        "role": row.role,
        "content": row.content,
        "provider": row.provider,
        "model": row.model,
        "usage": row.usage_json or {},
        "created_at": row.created_at,
    }


def _conversation_response(row, include_messages=False):
    result = {
        "id": row.id,
        "title": row.title,
        "model_source": row.model_source,
        "model": row.model,
        "connection_id": row.connection_id,
        "local_agent_id": row.local_agent_id,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "message_count": len(row.messages),
        "last_message": row.messages[-1].content[:180] if row.messages else "",
    }
    if include_messages:
        result["messages"] = [_message_response(item) for item in row.messages]
    return result


@router.get("/conversations")
def list_conversations(workspace_id: int, db: Session = Depends(get_db),
                       user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    rows = db.query(models.WorkspaceConversation).filter(
        models.WorkspaceConversation.workspace_id == workspace_id,
        models.WorkspaceConversation.created_by_user_id == user.id,
    ).order_by(models.WorkspaceConversation.updated_at.desc()).limit(100).all()
    return {"items": [_conversation_response(row) for row in rows]}


@router.post("/conversations", status_code=201)
def create_conversation(workspace_id: int, payload: ConversationCreate,
                        db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    if payload.model_source == "cloud":
        connection = db.query(models.ProviderConnection).filter(
            models.ProviderConnection.id == payload.connection_id,
            models.ProviderConnection.workspace_id == workspace_id,
            models.ProviderConnection.is_enabled.is_(True),
        ).first()
        if connection is None:
            raise HTTPException(status_code=404, detail="Enabled provider connection not found")
    else:
        agent = db.query(models.LocalAgent).filter(
            models.LocalAgent.id == payload.local_agent_id,
            models.LocalAgent.workspace_id == workspace_id,
            models.LocalAgent.status == "active",
            models.LocalAgent.revoked_at.is_(None),
        ).first()
        if agent is None:
            raise HTTPException(status_code=404, detail="Paired local device not found")
        if not (agent.capabilities_json or {}).get("ollama_inference"):
            raise HTTPException(status_code=403, detail="Local inference is not enabled for this device")
        if payload.model not in (agent.local_models_json or []):
            raise HTTPException(status_code=422, detail="Choose a model reported by this paired device")

    row = models.WorkspaceConversation(
        id=str(uuid.uuid4()), workspace_id=workspace_id,
        created_by_user_id=user.id, title=payload.title,
        model_source=payload.model_source, model=payload.model,
        connection_id=payload.connection_id, local_agent_id=payload.local_agent_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _conversation_response(row, include_messages=True)


@router.get("/conversations/{conversation_id}")
def get_conversation(workspace_id: int, conversation_id: str,
                     db: Session = Depends(get_db),
                     user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    row = _conversation(db, workspace_id, conversation_id, user)
    return _conversation_response(row, include_messages=True)


@router.post("/conversations/{conversation_id}/messages", status_code=201)
def append_message(workspace_id: int, conversation_id: str, payload: MessageCreate,
                   db: Session = Depends(get_db),
                   user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    conversation = _conversation(db, workspace_id, conversation_id, user)
    if len(conversation.messages) >= 200:
        raise HTTPException(status_code=409, detail="Conversation reached the 200-message limit; start a new conversation")
    safe_usage = {}
    if payload.usage:
        for key in ("prompt_tokens", "completion_tokens", "total_tokens", "estimated_cost_usd"):
            value = payload.usage.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                safe_usage[key] = value
    conversation.updated_at = datetime.now(timezone.utc)
    row = models.WorkspaceConversationMessage(
        id=str(uuid.uuid4()), conversation_id=conversation.id,
        sequence=len(conversation.messages) + 1,
        role=payload.role, content=payload.content,
        provider=(payload.provider or "")[:40] or None,
        model=(payload.model or conversation.model)[:120],
        usage_json=safe_usage,
    )
    if payload.role == "user" and conversation.title == "New conversation":
        conversation.title = payload.content[:117].strip() + ("..." if len(payload.content) > 120 else "")
    db.add(row)
    db.commit()
    db.refresh(row)
    return _message_response(row)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(workspace_id: int, conversation_id: str,
                        db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    row = _conversation(db, workspace_id, conversation_id, user)
    db.delete(row)
    db.commit()
    return None


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def rename_title_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Conversation title cannot be blank")
        return value


@router.patch("/conversations/{conversation_id}")
def rename_conversation(workspace_id: int, conversation_id: str, payload: ConversationRename,
                        db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    row = _conversation(db, workspace_id, conversation_id, user)
    row.title = payload.title
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return _conversation_response(row)


MAX_DOCUMENT_BYTES = 10 * 1024 * 1024
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_EXTRACTED_CHARS = 120_000
MAX_CONVERSATION_ATTACHMENTS = 20
MAX_DOCX_EXPANDED_BYTES = 20 * 1024 * 1024
ALLOWED_IMAGES = {".jpg", ".jpeg", ".png", ".webp"}


def _extract_attachment(filename: str, data: bytes):
    suffix = PurePath(filename).suffix.lower()
    if suffix in {".txt", ".md", ".csv"}:
        if data.startswith((b"MZ", bytes((0x7f,)) + b"ELF", b"#!")) or b"\x00" in data:
            raise HTTPException(status_code=415, detail="Binary or executable content is not accepted as text")
        try:
            content = data.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=415, detail="Text files must use UTF-8 encoding") from exc
        probe = content.lstrip().lower()
        if probe.startswith(("<!doctype html", "<html", "<svg")) or (probe.startswith("<?xml") and "<svg" in probe[:2048]):
            raise HTTPException(status_code=415, detail="HTML and SVG content are not supported")
        if any(ord(char) < 32 and char not in "\t\n\r" for char in content):
            raise HTTPException(status_code=415, detail="Text file contains unsupported control characters")
        if suffix == ".csv":
            try:
                lines = []
                for index, row in enumerate(csv.reader(io.StringIO(content), strict=True)):
                    if index >= 2000:
                        raise HTTPException(status_code=413, detail="CSV exceeds the 2,000-row extraction limit")
                    lines.append(" | ".join(cell[:2000] for cell in row[:50]))
                content = "\n".join(lines)
            except csv.Error as exc:
                raise HTTPException(status_code=415, detail="Malformed CSV file") from exc
        mime = "text/csv" if suffix == ".csv" else "text/markdown" if suffix == ".md" else "text/plain"
        return mime, content[:MAX_EXTRACTED_CHARS], "ready"
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise HTTPException(status_code=415, detail="File content does not match a PDF")
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise HTTPException(status_code=415, detail="Encrypted PDFs are not supported")
            if len(reader.pages) > 100:
                raise HTTPException(status_code=413, detail="PDF exceeds the 100-page extraction limit")
            chunks, remaining = [], MAX_EXTRACTED_CHARS
            for page in reader.pages:
                if remaining <= 0:
                    break
                chunk = (page.extract_text() or "")[:remaining]
                chunks.append(chunk)
                remaining -= len(chunk)
            return "application/pdf", "\n".join(chunks), "ready"
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=415, detail="PDF is malformed or could not be safely extracted") from exc
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 200 or sum(item.file_size for item in entries) > MAX_DOCX_EXPANDED_BYTES:
                    raise HTTPException(status_code=413, detail="DOCX archive exceeds safe extraction limits")
                if any(item.filename.startswith("/") or "\\" in item.filename or ".." in PurePath(item.filename).parts for item in entries):
                    raise HTTPException(status_code=415, detail="DOCX contains unsafe archive paths")
                if any("vbaproject" in item.filename.lower() or item.filename.lower().endswith(".bin") for item in entries):
                    raise HTTPException(status_code=415, detail="DOCX macro or embedded binary content is not supported")
                if "[Content_Types].xml" not in archive.namelist() or "word/document.xml" not in archive.namelist():
                    raise HTTPException(status_code=415, detail="File content does not match a DOCX document")
                for relationship in (item for item in entries if item.filename.lower().endswith(".rels")):
                    rel_root = ET.fromstring(archive.read(relationship.filename))
                    if any(key.rsplit("}", 1)[-1].lower() == "targetmode" and value.lower() == "external"
                           for node in rel_root.iter() for key, value in node.attrib.items()):
                        raise HTTPException(status_code=415, detail="DOCX external relationships are not supported")
                xml = archive.read("word/document.xml")
            root = ET.fromstring(xml)
            values = [node.text or "" for node in root.iter() if node.tag.endswith("}t")]
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "\n".join(values)[:MAX_EXTRACTED_CHARS], "ready"
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=415, detail="DOCX is malformed or could not be safely extracted") from exc
    if suffix in ALLOWED_IMAGES:
        try:
            from PIL import Image
            image = Image.open(io.BytesIO(data))
            image.verify()
            image = Image.open(io.BytesIO(data))
            if image.format not in {"JPEG", "PNG", "WEBP"} or image.width > 8192 or image.height > 8192 or image.width * image.height > 25_000_000:
                raise HTTPException(status_code=413, detail="Image dimensions or format exceed supported limits")
            mime = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}[image.format]
            return mime, "", "vision_unavailable"
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=415, detail="Image is malformed or unsupported") from exc
    raise HTTPException(status_code=415, detail="Supported formats: PDF, DOCX, TXT, Markdown, CSV, JPEG, PNG and WebP")


def _attachment_response(row):
    return {
        "id": row.id, "name": row.display_name, "mime_type": row.verified_mime,
        "size": row.byte_size, "sha256": row.sha256,
        "extraction_status": row.extraction_status,
        "preview": row.extracted_text[:4000],
        "vision_status": "unknown" if row.verified_mime.startswith("image/") else "not_applicable",
        "created_at": row.created_at,
    }


@router.get("/conversations/{conversation_id}/attachments")
def list_attachments(workspace_id: int, conversation_id: str,
                     db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    conversation = _conversation(db, workspace_id, conversation_id, user)
    rows = db.query(models.WorkspaceChatAttachment).filter(
        models.WorkspaceChatAttachment.conversation_id == conversation.id,
        models.WorkspaceChatAttachment.workspace_id == workspace_id,
        models.WorkspaceChatAttachment.owner_user_id == user.id,
    ).order_by(models.WorkspaceChatAttachment.created_at.asc()).all()
    return {"items": [_attachment_response(row) for row in rows]}


@router.post("/conversations/{conversation_id}/attachments", status_code=201)
async def upload_attachment(workspace_id: int, conversation_id: str,
                            file: UploadFile = File(...),
                            db: Session = Depends(get_db),
                            user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    conversation = _conversation(db, workspace_id, conversation_id, user)
    count = db.query(models.WorkspaceChatAttachment).filter(
        models.WorkspaceChatAttachment.conversation_id == conversation.id
    ).count()
    if count >= MAX_CONVERSATION_ATTACHMENTS:
        raise HTTPException(status_code=409, detail="Conversation reached the 20-attachment limit")

    owner_bytes = db.query(models.WorkspaceChatAttachment.byte_size).filter(
        models.WorkspaceChatAttachment.owner_user_id == user.id
    ).all()
    if sum(item[0] for item in owner_bytes) >= 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Your account reached the 50 MiB attachment-storage limit")
    name = (file.filename or "attachment").replace("\\", "/").split("/")[-1].strip()
    if not name or len(name) > 255:
        raise HTTPException(status_code=400, detail="Invalid attachment filename")
    suffix = PurePath(name).suffix.lower()
    limit = MAX_IMAGE_BYTES if suffix in ALLOWED_IMAGES else MAX_DOCUMENT_BYTES
    data = await file.read(limit + 1)
    await file.close()
    if not data or len(data) > limit:
        raise HTTPException(status_code=413, detail="Attachment is empty or exceeds its file-size limit")
    if sum(item[0] for item in owner_bytes) + len(data) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Your account would exceed the 50 MiB attachment-storage limit")
    mime, extracted, status = _extract_attachment(name, data)
    row = models.WorkspaceChatAttachment(
        id=str(uuid.uuid4()), conversation_id=conversation.id, workspace_id=workspace_id,
        owner_user_id=user.id, display_name=name, verified_mime=mime, byte_size=len(data),
        sha256=hashlib.sha256(data).hexdigest(), extraction_status=status,
        extracted_text=extracted, content_bytes=data,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _attachment_response(row)


@router.delete("/conversations/{conversation_id}/attachments/{attachment_id}", status_code=204)
def delete_attachment(workspace_id: int, conversation_id: str, attachment_id: str,
                      db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    conversation = _conversation(db, workspace_id, conversation_id, user)
    row = db.query(models.WorkspaceChatAttachment).filter(
        models.WorkspaceChatAttachment.id == attachment_id,
        models.WorkspaceChatAttachment.conversation_id == conversation.id,
        models.WorkspaceChatAttachment.workspace_id == workspace_id,
        models.WorkspaceChatAttachment.owner_user_id == user.id,
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Attachment not found")
    db.delete(row)
    db.commit()
    return None
