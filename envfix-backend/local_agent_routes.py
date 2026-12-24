"""Secure pairing and read-only inventory for developer-owned local EnvFix agents."""
import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, constr
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/local-agents", tags=["local agents"])


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _workspace_admin(db: Session, user: models.User, workspace_id: int):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.role.in_(["owner", "admin"]),
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _agent_from_token(db: Session, authorization: Optional[str]):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Local agent credential required")
    raw_token = authorization[7:].strip()
    if len(raw_token) < 40 or len(raw_token) > 200:
        raise HTTPException(status_code=401, detail="Invalid local agent credential")
    agent = db.query(models.LocalAgent).filter(
        models.LocalAgent.token_hash == _hash(raw_token),
        models.LocalAgent.status == "active",
        models.LocalAgent.revoked_at.is_(None),
    ).first()
    if not agent:
        raise HTTPException(status_code=401, detail="Local agent credential is invalid or revoked")
    expires = agent.credential_expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Local agent credential expired; pair this device again")
    return agent


class PairingCodeCreate(BaseModel):
    label: str = Field(default="My computer", min_length=1, max_length=80)


class PairAgentRequest(BaseModel):
    pairing_code: str = Field(min_length=16, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    platform: str = Field(default="unknown", min_length=1, max_length=40)


class AgentHeartbeat(BaseModel):
    ollama_reachable: bool = False
    models: List[constr(max_length=120)] = Field(default_factory=list, max_length=100)
    agent_version: str = Field(default="0.1.0", max_length=32)


@router.post("/workspaces/{workspace_id}/pairing-codes", status_code=201)
def create_pairing_code(workspace_id: int, payload: PairingCodeCreate,
                        db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _workspace_admin(db, user, workspace_id)
    raw_code = secrets.token_urlsafe(24)
    row = models.LocalAgentPairingCode(
        id=str(uuid.uuid4()), workspace_id=workspace_id,
        created_by_user_id=user.id, label=payload.label.strip(),
        code_hash=_hash(raw_code),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.add(row)
    db.commit()
    return {"pairing_code": raw_code, "expires_at": row.expires_at,
            "workspace_id": workspace_id,
            "instructions": "Use this code once with envfix-agent pair. It expires in 10 minutes."}


@router.post("/pair", status_code=201)
def pair_agent(payload: PairAgentRequest, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    code_hash = _hash(payload.pairing_code.strip())
    consumed = db.query(models.LocalAgentPairingCode).filter(
        models.LocalAgentPairingCode.code_hash == code_hash,
        models.LocalAgentPairingCode.used_at.is_(None),
        models.LocalAgentPairingCode.expires_at > now,
    ).update({"used_at": now}, synchronize_session=False)
    if consumed != 1:
        db.rollback()
        raise HTTPException(status_code=401, detail="Pairing code is invalid, expired, or already used")
    pairing = db.query(models.LocalAgentPairingCode).filter(
        models.LocalAgentPairingCode.code_hash == code_hash
    ).first()
    raw_token = secrets.token_urlsafe(48)
    credential_expires = now + timedelta(days=30)
    agent = models.LocalAgent(
        id=str(uuid.uuid4()), workspace_id=pairing.workspace_id,
        created_by_user_id=pairing.created_by_user_id,
        name=payload.name.strip(), platform=payload.platform.strip().lower(),
        token_hash=_hash(raw_token), status="active",
        credential_expires_at=credential_expires,
        capabilities_json={"ollama": True, "remote_commands": False},
    )
    db.add(agent)
    db.commit()
    return {"agent_id": agent.id, "workspace_id": agent.workspace_id,
            "agent_token": raw_token, "status": "active",
            "credential_expires_at": credential_expires,
            "message": "Store this credential securely. It is shown only once; it expires in 30 days."}


@router.post("/heartbeat")
def heartbeat(payload: AgentHeartbeat,
              authorization: Optional[str] = Header(default=None),
              db: Session = Depends(get_db)):
    agent = _agent_from_token(db, authorization)
    safe_models = []
    for name in payload.models:
        if isinstance(name, str):
            clean = name.strip()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}", clean) and clean not in safe_models:
                safe_models.append(clean)
    agent.last_seen_at = datetime.now(timezone.utc)
    agent.ollama_reachable = bool(payload.ollama_reachable)
    agent.local_models_json = safe_models[:100] if payload.ollama_reachable else []
    agent.agent_version = payload.agent_version.strip()[:32]
    db.commit()
    return {"status": "ok", "agent_id": agent.id, "next_heartbeat_seconds": 30}


@router.get("/workspaces/{workspace_id}")
def list_agents(workspace_id: int, db: Session = Depends(get_db),
                user: models.User = Depends(current_user)):
    _workspace_member(db, user, workspace_id)
    rows = db.query(models.LocalAgent).filter(
        models.LocalAgent.workspace_id == workspace_id,
        models.LocalAgent.status == "active",
    ).order_by(models.LocalAgent.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    items = []
    for row in rows:
        last_seen = row.last_seen_at
        if last_seen and last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=timezone.utc)
        items.append({
            "id": row.id, "name": row.name, "platform": row.platform,
            "status": row.status,
            "online": bool(last_seen and (now - last_seen).total_seconds() <= 90),
            "last_seen_at": row.last_seen_at,
            "ollama_reachable": row.ollama_reachable,
            "models": row.local_models_json or [],
            "agent_version": row.agent_version, "created_at": row.created_at,
            "ollama_inference_enabled": bool((row.capabilities_json or {}).get("ollama_inference")),
        })
    return {"items": items}


@router.delete("/workspaces/{workspace_id}/{agent_id}")
def revoke_agent(workspace_id: int, agent_id: str,
                 db: Session = Depends(get_db),
                 user: models.User = Depends(current_user)):
    _workspace_admin(db, user, workspace_id)
    agent = db.query(models.LocalAgent).filter(
        models.LocalAgent.id == agent_id,
        models.LocalAgent.workspace_id == workspace_id,
    ).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Local agent not found")
    agent.status = "revoked"
    agent.revoked_at = datetime.now(timezone.utc)
    agent.token_hash = _hash(secrets.token_urlsafe(48))
    db.commit()
    return {"status": "revoked", "agent_id": agent.id}


class LocalInferenceCreate(BaseModel):
    model: str = Field(min_length=1, max_length=120)
    prompt: constr(min_length=1, max_length=16000)
    system_prompt: constr(max_length=2000) = ""
    max_output_tokens: int = Field(default=1024, ge=1, le=4096)


class LocalInferenceResult(BaseModel):
    output: constr(max_length=64000) = ""
    error: constr(max_length=500) = ""
    prompt_tokens: int = Field(default=0, ge=0, le=1000000)
    completion_tokens: int = Field(default=0, ge=0, le=1000000)


def _workspace_member(db: Session, user: models.User, workspace_id: int):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.user_id == user.id,
        models.OrganizationMembership.org_id == workspace_id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _audit_inference(db, workspace_id, actor_id, event_type, request_id, model):
    db.add(models.ToolAuditEvent(
        workspace_id=workspace_id,
        actor_user_id=actor_id,
        tool_name="local_agent.inference",
        event_type=event_type,
        summary="Local Ollama inference " + event_type,
        metadata_json={"request_id": request_id, "model": model},
    ))


@router.patch("/workspaces/{workspace_id}/{agent_id}/inference-capability")
def set_inference_capability(workspace_id: int, agent_id: str, enabled: bool,
                             db: Session = Depends(get_db),
                             user: models.User = Depends(current_user)):
    _workspace_admin(db, user, workspace_id)
    agent = db.query(models.LocalAgent).filter(
        models.LocalAgent.id == agent_id,
        models.LocalAgent.workspace_id == workspace_id,
        models.LocalAgent.status == "active",
    ).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Active local agent not found")
    caps = dict(agent.capabilities_json or {})
    caps["ollama_inference"] = bool(enabled)
    agent.capabilities_json = caps
    _audit_inference(db, workspace_id, user.id,
                     "capability_enabled" if enabled else "capability_disabled",
                     agent_id, "workspace capability")
    db.commit()
    return {"agent_id": agent.id, "ollama_inference_enabled": bool(enabled)}


@router.post("/workspaces/{workspace_id}/{agent_id}/inference", status_code=202)
def create_local_inference(workspace_id: int, agent_id: str, payload: LocalInferenceCreate,
                           db: Session = Depends(get_db),
                           user: models.User = Depends(current_user)):
    _workspace_member(db, user, workspace_id)
    agent = db.query(models.LocalAgent).filter(
        models.LocalAgent.id == agent_id,
        models.LocalAgent.workspace_id == workspace_id,
        models.LocalAgent.status == "active",
    ).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Active local agent not found")
    if not (agent.capabilities_json or {}).get("ollama_inference"):
        raise HTTPException(status_code=403, detail="Workspace admin has not enabled local inference for this device")
    if not agent.ollama_reachable:
        raise HTTPException(status_code=409, detail="Ollama is not currently reachable on this device")
    if payload.model not in (agent.local_models_json or []):
        raise HTTPException(status_code=422, detail="Choose a model reported by this paired device")
    now = datetime.now(timezone.utc)
    request_id = str(uuid.uuid4())
    row = models.LocalAgentInferenceRequest(
        id=request_id, workspace_id=workspace_id, agent_id=agent_id,
        requested_by_user_id=user.id, model=payload.model,
        prompt=payload.prompt, system_prompt=payload.system_prompt,
        max_output_tokens=payload.max_output_tokens, status="queued",
        expires_at=now + timedelta(minutes=10),
    )
    db.add(row)
    _audit_inference(db, workspace_id, user.id, "requested", request_id, payload.model)
    db.commit()
    return {"id": request_id, "status": "queued", "expires_at": row.expires_at}


@router.get("/workspaces/{workspace_id}/inference/{request_id}")
def get_local_inference(workspace_id: int, request_id: str,
                        db: Session = Depends(get_db),
                        user: models.User = Depends(current_user)):
    _workspace_member(db, user, workspace_id)
    row = db.query(models.LocalAgentInferenceRequest).filter(
        models.LocalAgentInferenceRequest.id == request_id,
        models.LocalAgentInferenceRequest.workspace_id == workspace_id,
        models.LocalAgentInferenceRequest.requested_by_user_id == user.id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Inference request not found")
    return {"id": row.id, "status": row.status, "model": row.model,
            "output": row.output_text, "error": row.error_summary,
            "prompt_tokens": row.prompt_tokens, "completion_tokens": row.completion_tokens,
            "created_at": row.created_at, "completed_at": row.completed_at}


@router.get("/inference/next")
def claim_local_inference(authorization: Optional[str] = Header(default=None),
                          db: Session = Depends(get_db)):
    agent = _agent_from_token(db, authorization)
    if not (agent.capabilities_json or {}).get("ollama_inference"):
        return {"request": None}
    now = datetime.now(timezone.utc)
    stale = db.query(models.LocalAgentInferenceRequest).filter(
        models.LocalAgentInferenceRequest.agent_id == agent.id,
        models.LocalAgentInferenceRequest.status == "claimed",
        models.LocalAgentInferenceRequest.claim_expires_at <= now,
        models.LocalAgentInferenceRequest.expires_at > now,
    ).all()
    for item in stale:
        item.status = "queued"
        item.claimed_at = None
        item.claim_expires_at = None
    db.flush()
    row = db.query(models.LocalAgentInferenceRequest).filter(
        models.LocalAgentInferenceRequest.agent_id == agent.id,
        models.LocalAgentInferenceRequest.status == "queued",
        models.LocalAgentInferenceRequest.expires_at > now,
    ).order_by(models.LocalAgentInferenceRequest.created_at.asc()).with_for_update(skip_locked=True).first()
    if not row:
        db.commit()
        return {"request": None}
    row.status = "claimed"
    row.claimed_at = now
    row.claim_expires_at = now + timedelta(minutes=4)
    db.commit()
    return {"request": {"id": row.id, "model": row.model,
            "prompt": row.prompt, "system_prompt": row.system_prompt,
            "max_output_tokens": row.max_output_tokens}}


@router.post("/inference/{request_id}/result")
def submit_local_inference_result(request_id: str, payload: LocalInferenceResult,
                                  authorization: Optional[str] = Header(default=None),
                                  db: Session = Depends(get_db)):
    agent = _agent_from_token(db, authorization)
    row = db.query(models.LocalAgentInferenceRequest).filter(
        models.LocalAgentInferenceRequest.id == request_id,
        models.LocalAgentInferenceRequest.agent_id == agent.id,
        models.LocalAgentInferenceRequest.status == "claimed",
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Active inference request not found for this device")
    now = datetime.now(timezone.utc)
    lease = row.claim_expires_at
    if lease and lease.tzinfo is None:
        lease = lease.replace(tzinfo=timezone.utc)
    expiry = row.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if not lease or lease <= now or expiry <= now:
        row.status = "expired"
        row.error_summary = "Local inference request expired before completion."
        db.commit()
        raise HTTPException(status_code=410, detail="Inference request lease expired")
    if payload.error:
        row.status = "failed"
        row.error_summary = payload.error.strip()[:500]
    else:
        row.status = "completed"
        row.output_text = payload.output
        row.prompt_tokens = payload.prompt_tokens
        row.completion_tokens = payload.completion_tokens
        db.add(models.ModelUsage(id=str(uuid.uuid4()), request_id=row.id, workspace_id=row.workspace_id,
            created_by_user_id=row.requested_by_user_id, provider_connection_id=None, provider="ollama",
            model=row.model, prompt_tokens=row.prompt_tokens, completion_tokens=row.completion_tokens,
            total_tokens=row.prompt_tokens + row.completion_tokens, estimated_cost_usd=None))
    row.completed_at = now
    _audit_inference(db, row.workspace_id, row.requested_by_user_id,
                     "failed" if payload.error else "completed", row.id, row.model)
    db.commit()
    return {"id": row.id, "status": row.status}
