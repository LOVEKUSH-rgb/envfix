"""Unified workspace model catalog with explicit capability and pricing provenance.

Provider catalogs and local device inventory are treated as untrusted observations.
Unknown capabilities, prices, and account quotas remain unknown rather than guessed.
"""
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from credential_vault import decrypt_provider_secret
from database import get_db
from free_model_routes import fetch_openrouter_free_models
from provider_catalog_routes import (
    _get_json, _normalize_gemini_models, _normalize_groq_models,
    GEMINI_MODELS_URL, GROQ_MODELS_URL,
)

router = APIRouter(prefix="/api/workspaces/{workspace_id}/models", tags=["model catalog"])


def _member(db: Session, workspace_id: int, user: models.User):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _base_entry(provider: str, model_id: str, name: str, *, connection=None,
                context_length=None, free_tier_status="unknown",
                pricing_status="unknown", input_price=None, output_price=None,
                automatic_free_routing=False, source="connection_default",
                capabilities=None, availability="connected") -> dict[str, Any]:
    return {
        "provider": provider,
        "connection_id": connection.id if connection else None,
        "connection_label": connection.label if connection else None,
        "model_id": model_id,
        "name": name,
        "availability": availability,
        "pricing_status": pricing_status,
        "input_cost_per_million_usd": input_price,
        "output_cost_per_million_usd": output_price,
        "free_tier_status": free_tier_status,
        "automatic_free_routing": bool(automatic_free_routing),
        "capabilities": {
            "text": True,
            "vision": None,
            "tools": None,
            "structured_output": None,
            "context_length": context_length if isinstance(context_length, int) and context_length > 0 else None,
        } | (capabilities or {}),
        "source": source,
    }


def _configured_pricing(connection):
    a, b = connection.input_cost_per_million_usd, connection.output_cost_per_million_usd
    if a is not None and b is not None:
        return "configured", a, b
    return "unknown", None, None


def _normalize_live_model(provider: str, item: dict, connection) -> dict:
    model_id = item["id"]
    if provider == "openrouter":
        return _base_entry(
            provider, model_id, item.get("name") or model_id, connection=connection,
            context_length=item.get("context_length"), free_tier_status="verified_zero_price_free_variant",
            pricing_status="verified_zero_price", input_price=0.0, output_price=0.0,
            automatic_free_routing=True, source="openrouter_live_catalog",
        )
    if provider == "gemini":
        return _base_entry(
            provider, model_id, item.get("name") or model_id, connection=connection,
            context_length=item.get("context_length"),
            free_tier_status="account_project_eligibility_unverified",
            pricing_status="unknown", source="gemini_authenticated_model_catalog",
        )
    return _base_entry(
        provider, model_id, item.get("name") or model_id, connection=connection,
        context_length=item.get("context_length"),
        free_tier_status="unknown_account_and_model_pricing",
        pricing_status="unknown", source="groq_authenticated_model_catalog",
    )


@router.get("/catalog")
async def unified_model_catalog(
    workspace_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Return connected cloud models and paired local models with honest metadata."""
    _member(db, workspace_id, user)
    refreshed_at = datetime.now(timezone.utc).isoformat()
    entries: list[dict[str, Any]] = []
    warnings: list[dict[str, str]] = []

    connections = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.workspace_id == workspace_id,
        models.ProviderConnection.is_enabled.is_(True),
    ).order_by(models.ProviderConnection.provider, models.ProviderConnection.label).all()

    for connection in connections:
        provider = connection.provider
        if provider in {"openrouter", "gemini", "groq"}:
            try:
                if provider == "openrouter":
                    live_models = await fetch_openrouter_free_models()
                else:
                    api_key = decrypt_provider_secret(connection.encrypted_api_key)
                    if provider == "gemini":
                        payload = await _get_json(GEMINI_MODELS_URL + "?pageSize=100", api_key, "Gemini", google_header=True)
                        live_models = _normalize_gemini_models(payload)
                    else:
                        payload = await _get_json(GROQ_MODELS_URL, api_key, "Groq")
                        live_models = _normalize_groq_models(payload)
                entries.extend(_normalize_live_model(provider, item, connection) for item in live_models)
                if provider == "openrouter" and connection.default_model == "openrouter/free":
                    entries.append(_base_entry(
                        provider, "openrouter/free", "OpenRouter Free Router", connection=connection,
                        free_tier_status="provider_managed_free_router", pricing_status="verified_zero_price",
                        input_price=0.0, output_price=0.0, automatic_free_routing=True,
                        source="openrouter_provider_managed_free_router",
                    ))
            except (HTTPException, RuntimeError, ValueError) as exc:
                detail = exc.detail if isinstance(exc, HTTPException) else "Saved provider credential could not be decrypted"
                warnings.append({"provider": provider, "connection_id": connection.id, "message": str(detail)[:240]})
        else:
            pricing_status, input_price, output_price = _configured_pricing(connection)
            entries.append(_base_entry(
                provider, connection.default_model, connection.default_model, connection=connection,
                pricing_status=pricing_status, input_price=input_price, output_price=output_price,
                free_tier_status="not_verified", source="configured_connection_default",
            ))

    agents = db.query(models.LocalAgent).filter(
        models.LocalAgent.workspace_id == workspace_id,
        models.LocalAgent.status == "active",
        models.LocalAgent.revoked_at.is_(None),
    ).order_by(models.LocalAgent.name).all()
    now = datetime.now(timezone.utc)
    for agent in agents:
        last_seen = agent.last_seen_at
        if last_seen and last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        online = bool(last_seen and (now - last_seen).total_seconds() <= 90)
        reachable = online and bool(agent.ollama_reachable)
        enabled = bool((agent.capabilities_json or {}).get("ollama_inference"))
        for model_id in (agent.local_models_json or []):
            entries.append(_base_entry(
                "ollama", model_id, model_id,
                free_tier_status="local_hardware_cost",
                pricing_status="local_hardware_not_metered",
                automatic_free_routing=False,
                source="paired_device_heartbeat",
                availability="local_ready" if reachable and enabled else ("local_online_disabled" if reachable else "local_offline"),
                capabilities={"local_agent_id": agent.id, "local_agent_name": agent.name,
                              "ollama_inference_enabled": enabled, "device_online": online,
                              "ollama_reachable": bool(agent.ollama_reachable)},
            ))

    entries.sort(key=lambda item: (item["provider"], item["name"].casefold(), item["model_id"]))
    return {
        "workspace_id": workspace_id,
        "refreshed_at": refreshed_at,
        "count": len(entries),
        "models": entries,
        "warnings": warnings,
        "capability_note": "Only explicitly observed context length and supported text generation are populated. Null means unknown, not unsupported.",
        "pricing_note": "Configured prices are workspace-entered metadata. Verified free labels require current OpenRouter zero input/output prices and a :free model ID. Local hardware costs are not measured.",
    }
