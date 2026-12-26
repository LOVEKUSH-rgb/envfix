"""Persistent, user-owned workspace conversations for the EnvFix AI workspace."""
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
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
