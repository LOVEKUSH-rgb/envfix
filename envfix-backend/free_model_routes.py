"""Free-model discovery endpoints.

The OpenRouter public catalog is treated as untrusted provider data. Only models
whose published prompt and completion prices are both exactly zero are returned.
No provider credential is required for public catalog discovery.
"""
from decimal import Decimal, InvalidOperation

import httpx
import json
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
from bounded_http import ResponseTooLarge, read_bounded_body
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/models/catalog", tags=["free model hub"])
OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"


def _zero_price(value) -> bool:
    try:
        price = Decimal(str(value))
        return price.is_finite() and price == 0
    except (InvalidOperation, TypeError, ValueError):
        return False


def _normalize_free_models(payload: dict) -> list[dict]:
    """Return a small, validated public subset of OpenRouter's model catalog."""
    items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise ValueError("OpenRouter returned an invalid model catalog")
    free = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pricing = item.get("pricing")
        if not isinstance(pricing, dict):
            continue
        if not (_zero_price(pricing.get("prompt")) and _zero_price(pricing.get("completion"))):
            continue
        model_id = item.get("id")
        # Only :free variants are guaranteed not to require a funded OpenRouter
        # account. Other zero-priced models may still require purchased credits.
        if not isinstance(model_id, str) or not model_id.endswith(":free") or len(model_id) > 160:
            continue
        context_length = item.get("context_length")
        free.append({
            "id": model_id,
            "name": item.get("name") if isinstance(item.get("name"), str) else model_id,
            "description": item.get("description") if isinstance(item.get("description"), str) else "",
            "context_length": context_length if isinstance(context_length, int) and context_length > 0 else None,
            "pricing": {"prompt": "0", "completion": "0"},
            "provider": "openrouter",
            "is_free": True,
            "free_tier_status": "free_variant",
            "automatic_free_routing": True,
        })
    return sorted(free, key=lambda model: model["name"].casefold())


def _require_workspace_member(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")


async def fetch_openrouter_free_models() -> list[dict]:
    """Fetch and normalize the current public zero-priced OpenRouter models."""
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0), follow_redirects=False) as client:
            async with client.stream("GET", OPENROUTER_MODELS_URL) as response:
                if response.status_code == 429:
                    raise HTTPException(status_code=429, detail="OpenRouter catalog rate limit reached; retry later")
                if response.status_code >= 400:
                    raise HTTPException(status_code=502, detail="OpenRouter model catalog is temporarily unavailable")
                try:
                    raw_body = await read_bounded_body(response)
                except ResponseTooLarge as exc:
                    raise HTTPException(status_code=502, detail="OpenRouter model catalog exceeded the 2 MB safety limit") from exc
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="OpenRouter model catalog timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not reach OpenRouter model catalog") from exc
    try:
        return _normalize_free_models(json.loads(raw_body))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=502, detail="OpenRouter returned an invalid model catalog") from exc


async def is_currently_free_openrouter_model(model_id: str) -> bool:
    if model_id == "openrouter/free":
        return True
    if not model_id.endswith(":free"):
        return False
    return any(item["id"] == model_id for item in await fetch_openrouter_free_models())


@router.get("/openrouter/free")
async def list_openrouter_free_models(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    models_list = await fetch_openrouter_free_models()
    return {
        "provider": "openrouter",
        "source": "public_model_catalog",
        "free_only": True,
        "count": len(models_list),
        "models": models_list,
        "notice": "Only OpenRouter :free variants with zero input/output prices are listed. Other zero-priced models may require purchased credits. Free usage is rate-limited and availability can change.",
    }
