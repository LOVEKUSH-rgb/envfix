"""Workspace provider credential vault APIs.

Raw provider keys are accepted only at creation, encrypted before persistence,
and never returned by any response.
"""
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from credential_vault import encrypt_provider_secret, provider_key_hint
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/providers", tags=["model providers"])


class ProviderConnectionCreate(BaseModel):
    provider: Literal["openai", "anthropic", "gemini", "groq", "openrouter"]
    label: str = Field(min_length=2, max_length=80)
    default_model: str = Field(min_length=2, max_length=120)
    api_key: SecretStr
    input_cost_per_million_usd: Optional[float] = Field(default=None, ge=0, le=10000)
    output_cost_per_million_usd: Optional[float] = Field(default=None, ge=0, le=10000)

    @model_validator(mode="after")
    def pricing_must_be_configured_together(self):
        if (self.input_cost_per_million_usd is None) != (self.output_cost_per_million_usd is None):
            raise ValueError("Configure both input and output token prices, or leave both empty")
        return self

    @field_validator("label", "default_model")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value cannot be blank")
        return value

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        secret = value.get_secret_value()
        if len(secret) < 12 or len(secret) > 512 or not secret.strip():
            raise ValueError("API key must contain 12-512 characters")
        return value


def _require_workspace_member(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _require_workspace_admin(db: Session, workspace_id: int, user: models.User):
    membership = _require_workspace_member(db, workspace_id, user)
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")
    return membership


def _connection_response(connection: models.ProviderConnection) -> dict:
    return {
        "id": connection.id,
        "workspace_id": connection.workspace_id,
        "provider": connection.provider,
        "label": connection.label,
        "default_model": connection.default_model,
        "input_cost_per_million_usd": connection.input_cost_per_million_usd,
        "output_cost_per_million_usd": connection.output_cost_per_million_usd,
        "key_hint": connection.key_hint,
        "is_enabled": connection.is_enabled,
        "created_at": connection.created_at,
        "updated_at": connection.updated_at,
    }


@router.get("")
def list_provider_connections(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    connections = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.workspace_id == workspace_id
    ).order_by(models.ProviderConnection.created_at.desc()).all()
    return [_connection_response(item) for item in connections]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_provider_connection(
    workspace_id: int,
    payload: ProviderConnectionCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    secret = payload.api_key.get_secret_value().strip()
    try:
        encrypted = encrypt_provider_secret(secret)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    connection = models.ProviderConnection(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        provider=payload.provider,
        label=payload.label,
        default_model=payload.default_model,
        input_cost_per_million_usd=payload.input_cost_per_million_usd,
        output_cost_per_million_usd=payload.output_cost_per_million_usd,
        encrypted_api_key=encrypted,
        key_hint=provider_key_hint(secret),
        is_enabled=True,
    )
    try:
        db.add(connection)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A connection with this provider and label already exists in the workspace",
        ) from exc
    db.refresh(connection)
    return _connection_response(connection)


@router.post("/{connection_id}/disable")
def disable_provider_connection(
    workspace_id: int,
    connection_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
    ).first()
    if not connection:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    connection.is_enabled = False
    db.commit()
    db.refresh(connection)
    return _connection_response(connection)


@router.post("/{connection_id}/enable")
def enable_provider_connection(
    workspace_id: int,
    connection_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
    ).first()
    if not connection:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    connection.is_enabled = True
    db.commit()
    db.refresh(connection)
    return _connection_response(connection)


@router.delete("/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider_connection(
    workspace_id: int,
    connection_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
    ).first()
    if not connection:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    db.delete(connection)
    db.commit()
    return None
