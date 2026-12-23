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
    _workspace_admin(db, user, workspace_id)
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
