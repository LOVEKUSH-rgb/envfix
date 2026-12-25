"""Workspace provider credential vault APIs.

Raw provider keys are accepted only at creation, encrypted before persistence,
and never returned by any response.
"""
import uuid
import time
import json
from datetime import datetime, timezone
from typing import Literal, Optional

import httpx

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from credential_vault import decrypt_provider_secret, encrypt_provider_secret, provider_key_hint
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



def _provider_model_is_available(provider: str, default_model: str, model_ids: list[str]) -> bool:
    """Match provider model IDs without discarding OpenRouter vendor namespaces."""
    if provider == "openrouter":
        # OpenRouter IDs are namespaced (for example, vendor/model:free).
        # Keep the full ID: comparing only the final path segment causes false negatives.
        return default_model in set(model_ids)

    if provider == "gemini":
        target = default_model.removeprefix("models/")
        available = {value.removeprefix("models/") for value in model_ids}
        return target in available

    return default_model in set(model_ids)


async def _fetch_provider_models(provider: str, api_key: str) -> dict:
    """Validate a saved key using a bounded, non-generative model-list request."""
    endpoints = {
        "openai": ("https://api.openai.com/v1/models", {"Authorization": f"Bearer {api_key}"}),
        "anthropic": ("https://api.anthropic.com/v1/models", {
            "x-api-key": api_key, "anthropic-version": "2023-06-01",
        }),
        "gemini": ("https://generativelanguage.googleapis.com/v1beta/models", {
            "x-goog-api-key": api_key,
        }),
        "groq": ("https://api.groq.com/openai/v1/models", {"Authorization": f"Bearer {api_key}"}),
        "openrouter": ("https://openrouter.ai/api/v1/models", {"Authorization": f"Bearer {api_key}"}),
    }
    url, headers = endpoints[provider]
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0), follow_redirects=False) as client:
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code in {401, 403}:
                    return {"status": "invalid_credentials", "model_ids": []}
                if response.status_code == 429:
                    return {"status": "rate_limited", "model_ids": []}
                if not 200 <= response.status_code < 300:
                    return {"status": "provider_error", "model_ids": []}
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 2 * 1024 * 1024:
                        return {"status": "catalog_too_large", "model_ids": []}
    except httpx.TimeoutException:
        return {"status": "timeout", "model_ids": []}
    except httpx.HTTPError:
        return {"status": "unreachable", "model_ids": []}

    try:
        payload = json.loads(body)
    except (ValueError, TypeError):
        return {"status": "invalid_response", "model_ids": []}
    if not isinstance(payload, dict):
        return {"status": "invalid_response", "model_ids": []}
    rows = payload.get("models") if provider == "gemini" else payload.get("data")
    if not isinstance(rows, list):
        return {"status": "invalid_response", "model_ids": []}
    model_ids = []
    for row in rows[:2000]:
        if not isinstance(row, dict):
            continue
        value = row.get("name") if provider == "gemini" else row.get("id")
        if isinstance(value, str) and value.strip() and len(value) <= 200:
            model_ids.append(value.strip())
    return {"status": "connected", "model_ids": model_ids}


@router.post("/{connection_id}/test")
async def test_provider_connection(
    workspace_id: int,
    connection_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Check credentials and default-model visibility without generating tokens."""
    _require_workspace_admin(db, workspace_id, user)
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
    ).first()
    if not connection:
        raise HTTPException(status_code=404, detail="Provider connection not found")
    try:
        api_key = decrypt_provider_secret(connection.encrypted_api_key)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Saved provider credential could not be decrypted") from exc

    started = time.monotonic()
    result = await _fetch_provider_models(connection.provider, api_key)
    latency_ms = round((time.monotonic() - started) * 1000)
    status_value = result["status"]
    model_ids = result.get("model_ids", [])
    if status_value == "connected":
        if connection.provider == "openrouter" and connection.default_model == "openrouter/free":
            model_available = None
        else:
            model_available = _provider_model_is_available(
                connection.provider, connection.default_model, model_ids
            )
            if not model_available:
                status_value = "model_not_found"
    else:
        model_available = None

    return {
        "connection_id": connection.id,
        "provider": connection.provider,
        "status": status_value,
        "credential_valid": status_value in {"connected", "model_not_found"},
        "default_model": connection.default_model,
        "default_model_available": model_available,
        "model_count": len(model_ids),
        "latency_ms": latency_ms,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "uses_model_tokens": False,
        "message": {
            "connected": "Credential accepted. Model listing succeeded; no generation request was made.",
            "model_not_found": "Credential accepted, but the configured default model was not present in the provider's model list.",
            "invalid_credentials": "Provider rejected the saved credential. Check the API key.",
            "rate_limited": "Provider rate-limited this connection test. Try again later.",
            "timeout": "Provider did not respond before the 10-second timeout.",
            "unreachable": "Could not reach the provider. Check network access and try again.",
            "provider_error": "Provider returned an error while listing models.",
            "catalog_too_large": "Provider model catalog exceeded the safety limit.",
            "invalid_response": "Provider returned an unexpected model catalog response.",
        }.get(status_value, "Connection test completed."),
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
