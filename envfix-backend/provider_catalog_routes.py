"""Authenticated model discovery for workspace Gemini and Groq connections.

Discovery never assumes that a listed model is free. Gemini's published free-tier
model eligibility is account/project dependent; Groq's model-list endpoint does not
publish per-model prices or the caller's remaining quota.
"""
from typing import Any

import httpx
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import models
from bounded_http import ResponseTooLarge, read_bounded_body
from auth_routes import current_user
from credential_vault import decrypt_provider_secret
from database import get_db

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/models/catalog",
    tags=["free model hub"],
)

GEMINI_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"


def _require_workspace_admin(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")


def _get_connection(db: Session, workspace_id: int, connection_id: str, provider: str):
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
        models.ProviderConnection.provider == provider,
        models.ProviderConnection.is_enabled.is_(True),
    ).first()
    if not connection:
        raise HTTPException(status_code=404, detail=f"Enabled {provider} connection not found")
    try:
        return connection, decrypt_provider_secret(connection.encrypted_api_key)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Saved provider credential could not be decrypted") from exc


async def _get_json(url: str, api_key: str, provider: str, *, google_header: bool = False) -> dict[str, Any]:
    headers = {"x-goog-api-key": api_key} if google_header else {"Authorization": f"Bearer {api_key}"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), follow_redirects=False) as client:
            async with client.stream("GET", url, headers=headers) as response:
                if response.status_code in {401, 403}:
                    raise HTTPException(status_code=502, detail=f"{provider} rejected the saved credential; check the connection")
                if response.status_code == 429:
                    raise HTTPException(status_code=429, detail=f"{provider} catalog rate limit reached; retry later")
                if response.status_code >= 400:
                    raise HTTPException(status_code=502, detail=f"{provider} model catalog returned HTTP {response.status_code}")
                try:
                    raw_body = await read_bounded_body(response)
                except ResponseTooLarge as exc:
                    raise HTTPException(status_code=502, detail=f"{provider} model catalog exceeded the 2 MB safety limit") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail=f"{provider} model catalog timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach {provider} model catalog") from exc
    try:
        payload = json.loads(raw_body)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=f"{provider} returned an invalid model catalog") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=502, detail=f"{provider} returned an invalid model catalog")
    return payload


def _normalize_gemini_models(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = payload.get("models")
    if not isinstance(raw, list):
        raise ValueError("Gemini returned an invalid model catalog")
    normalized = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods") or []
        name = item.get("name")
        if not isinstance(name, str) or "generateContent" not in methods:
            continue
        model_id = name.removeprefix("models/")
        if not model_id or len(model_id) > 160:
            continue
        normalized.append({
            "id": model_id,
            "name": item.get("displayName") if isinstance(item.get("displayName"), str) else model_id,
            "description": item.get("description") if isinstance(item.get("description"), str) else "",
            "context_length": item.get("inputTokenLimit") if isinstance(item.get("inputTokenLimit"), int) else None,
            "provider": "gemini",
            "free_tier_status": "account_project_eligibility_unverified",
            "account_tier_verified": False,
            "automatic_free_routing": False,
        })
    return sorted(normalized, key=lambda item: item["name"].casefold())


def _normalize_groq_models(payload: dict[str, Any]) -> list[dict[str, Any]]:
    raw = payload.get("data")
    if not isinstance(raw, list):
        raise ValueError("Groq returned an invalid model catalog")
    normalized = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id")
        if not isinstance(model_id, str) or not model_id or len(model_id) > 160:
            continue
        normalized.append({
            "id": model_id,
            "name": model_id,
            "owned_by": item.get("owned_by") if isinstance(item.get("owned_by"), str) else "unknown",
            "context_length": item.get("context_window") if isinstance(item.get("context_window"), int) else None,
            "provider": "groq",
            "free_tier_status": "unknown_account_and_model_pricing",
            "account_tier_verified": False,
            "automatic_free_routing": False,
        })
    return sorted(normalized, key=lambda item: item["id"].casefold())


@router.get("/gemini")
async def list_gemini_models(
    workspace_id: int,
    connection_id: str = Query(min_length=1, max_length=36),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    _, api_key = _get_connection(db, workspace_id, connection_id, "gemini")
    payload = await _get_json(GEMINI_MODELS_URL + "?pageSize=100", api_key, "Gemini", google_header=True)
    try:
        items = _normalize_gemini_models(payload)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Gemini returned an invalid model catalog") from exc
    return {
        "provider": "gemini",
        "source": "authenticated_provider_model_catalog",
        "count": len(items),
        "models": items,
        "notice": "The published free-tier model list is not proof of project eligibility. Google applies quotas per project; verify your active tier in AI Studio. EnvFix will not use Gemini for automatic free-only routing.",
        "pricing_url": "https://ai.google.dev/gemini-api/docs/pricing",
        "rate_limits_url": "https://ai.google.dev/gemini-api/docs/rate-limits",
    }


@router.get("/groq")
async def list_groq_models(
    workspace_id: int,
    connection_id: str = Query(min_length=1, max_length=36),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_admin(db, workspace_id, user)
    _, api_key = _get_connection(db, workspace_id, connection_id, "groq")
    payload = await _get_json(GROQ_MODELS_URL, api_key, "Groq")
    try:
        items = _normalize_groq_models(payload)
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Groq returned an invalid model catalog") from exc
    return {
        "provider": "groq",
        "source": "authenticated_provider_model_catalog",
        "count": len(items),
        "models": items,
        "notice": "Groq's model list does not report your account's remaining quota or prove zero-cost access for each model. Pricing and limits are provider/account dependent; EnvFix excludes Groq from automatic free-only routing until verified.",
        "models_url": "https://console.groq.com/docs/models",
        "rate_limits_url": "https://console.groq.com/docs/rate-limits",
    }
