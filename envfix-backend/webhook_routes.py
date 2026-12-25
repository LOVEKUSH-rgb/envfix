"""Authenticated, replay-resistant webhook triggers for durable agent workflows."""
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from webhook_models import AgentWorkflowWebhook, AgentWorkflowWebhookDelivery
from auth_routes import current_user
from database import get_db
from execution_routes import TaskCreate, create_task
from workflow_graph import default_graph

router = APIRouter(tags=["workflow webhooks"])
EVENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,119}$")
EVENT_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,79}$")
MAX_BODY_BYTES = 24 * 1024
TIMESTAMP_TOLERANCE_SECONDS = 300


class WebhookCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    event_types: list[str] = Field(min_length=1, max_length=20)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("Name cannot be blank")
        return value

    @field_validator("event_types")
    @classmethod
    def clean_events(cls, values):
        cleaned = sorted(set(v.strip() for v in values))
        if len(cleaned) != len(values) or any(not EVENT_RE.fullmatch(v) for v in cleaned):
            raise ValueError("Event types must be unique identifiers (1-120 safe characters)")
        return cleaned


class WebhookEnabled(BaseModel):
    enabled: bool


def _membership(db, workspace_id, user):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _admin(membership):
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")


def _subscription_response(item):
    return {
        "id": item.id, "workflow_id": item.workflow_id, "workspace_id": item.workspace_id,
        "name": item.name, "event_types": item.event_types_json or [], "enabled": item.enabled,
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def _delivery_response(item):
    return {
        "id": item.id, "event_id": item.event_id, "event_type": item.event_type,
        "payload_sha256": item.payload_sha256, "status": item.status,
        "run_id": item.run_id, "error_summary": item.error_summary,
        "received_at": item.received_at, "processed_at": item.processed_at,
    }


def _secret():
    return secrets.token_urlsafe(32)


@router.post("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks", status_code=201)
def create_webhook(workspace_id: int, workflow_id: str, payload: WebhookCreate,
                   db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _admin(_membership(db, workspace_id, user))
    workflow = db.query(models.AgentWorkflow).filter_by(id=workflow_id, workspace_id=workspace_id).first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    raw = _secret()
    item = AgentWorkflowWebhook(
        id=str(uuid.uuid4()), workflow_id=workflow_id, workspace_id=workspace_id,
        created_by_user_id=user.id, name=payload.name, secret_hash=hashlib.sha256(raw.encode()).hexdigest(),
        event_types_json=payload.event_types, enabled=payload.enabled,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A webhook with this name already exists for the workflow") from exc
    db.refresh(item)
    return {**_subscription_response(item), "secret": raw, "delivery_url": f"/api/webhooks/{item.id}"}


@router.get("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks")
def list_webhooks(workspace_id: int, workflow_id: str, db: Session = Depends(get_db),
                  user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    workflow = db.query(models.AgentWorkflow.id).filter_by(id=workflow_id, workspace_id=workspace_id).first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    rows = db.query(AgentWorkflowWebhook).filter_by(workflow_id=workflow_id, workspace_id=workspace_id).order_by(AgentWorkflowWebhook.created_at.desc()).limit(100).all()
    return [_subscription_response(row) for row in rows]


@router.patch("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks/{subscription_id}")
def update_webhook(workspace_id: int, workflow_id: str, subscription_id: str, payload: WebhookEnabled,
                   db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _admin(_membership(db, workspace_id, user))
    item = db.query(AgentWorkflowWebhook).filter_by(
        id=subscription_id, workflow_id=workflow_id, workspace_id=workspace_id
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    item.enabled = payload.enabled
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return _subscription_response(item)


@router.post("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks/{subscription_id}/rotate-secret")
def rotate_webhook_secret(workspace_id: int, workflow_id: str, subscription_id: str,
                          db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _admin(_membership(db, workspace_id, user))
    item = db.query(AgentWorkflowWebhook).filter_by(
        id=subscription_id, workflow_id=workflow_id, workspace_id=workspace_id
    ).with_for_update().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    raw = _secret()
    item.secret_hash = hashlib.sha256(raw.encode()).hexdigest()
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": item.id, "secret": raw, "delivery_url": f"/api/webhooks/{item.id}"}


@router.delete("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks/{subscription_id}", status_code=204)
def delete_webhook(workspace_id: int, workflow_id: str, subscription_id: str,
                   db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _admin(_membership(db, workspace_id, user))
    item = db.query(AgentWorkflowWebhook).filter_by(
        id=subscription_id, workflow_id=workflow_id, workspace_id=workspace_id
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    db.delete(item)
    db.commit()
    return None


@router.get("/api/workspaces/{workspace_id}/workflows/{workflow_id}/webhooks/{subscription_id}/deliveries")
def list_webhook_deliveries(workspace_id: int, workflow_id: str, subscription_id: str,
                            limit: int = 50, db: Session = Depends(get_db),
                            user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    item = db.query(AgentWorkflowWebhook).filter_by(
        id=subscription_id, workflow_id=workflow_id, workspace_id=workspace_id
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    rows = db.query(AgentWorkflowWebhookDelivery).filter_by(
        subscription_id=subscription_id, workspace_id=workspace_id
    ).order_by(AgentWorkflowWebhookDelivery.received_at.desc()).limit(max(1, min(limit, 100))).all()
    return [_delivery_response(row) for row in rows]


@router.post("/api/webhooks/{subscription_id}")
async def receive_webhook(
    subscription_id: str, request: Request,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    timestamp: Optional[str] = Header(default=None, alias="X-EnvFix-Timestamp"),
    event_id: Optional[str] = Header(default=None, alias="X-EnvFix-Event-Id"),
    event_type: Optional[str] = Header(default=None, alias="X-EnvFix-Event-Type"),
    signature: Optional[str] = Header(default=None, alias="X-EnvFix-Signature"),
    db: Session = Depends(get_db),
):
    item = db.query(AgentWorkflowWebhook).filter_by(id=subscription_id, enabled=True).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Webhook not found")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Webhook bearer token required")
    supplied = authorization[7:].strip()
    digest = hashlib.sha256(supplied.encode()).hexdigest()
    if not secrets.compare_digest(digest, item.secret_hash):
        raise HTTPException(status_code=401, detail="Invalid webhook credentials")
    try:
        sent_at = int(timestamp or "")
    except ValueError:
        raise HTTPException(status_code=400, detail="A valid X-EnvFix-Timestamp is required")
    if abs(int(time.time()) - sent_at) > TIMESTAMP_TOLERANCE_SECONDS:
        raise HTTPException(status_code=401, detail="Webhook timestamp is outside the five-minute acceptance window")
    if not event_id or not EVENT_ID_RE.fullmatch(event_id):
        raise HTTPException(status_code=400, detail="A valid X-EnvFix-Event-Id is required")
    if not event_type or not EVENT_RE.fullmatch(event_type):
        raise HTTPException(status_code=400, detail="A valid X-EnvFix-Event-Type is required")
    if event_type not in (item.event_types_json or []):
        raise HTTPException(status_code=422, detail="Event type is not enabled for this webhook")
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                raise HTTPException(status_code=413, detail="Webhook payload exceeds 64 KiB")
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid Content-Length")
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise HTTPException(status_code=413, detail="Webhook payload exceeds 64 KiB")
        chunks.append(chunk)
    raw_body = b"".join(chunks)
    if not signature or not signature.startswith("sha256="):
        raise HTTPException(status_code=401, detail="A valid X-EnvFix-Signature is required")
    expected_signature = hmac.new(
        bytes.fromhex(item.secret_hash),
        (timestamp or "").encode("ascii") + b"." + raw_body,
        hashlib.sha256,
    ).hexdigest()
    if not secrets.compare_digest(signature[7:], expected_signature):
        raise HTTPException(status_code=401, detail="Invalid webhook signature")
    try:
        payload = json.loads(raw_body or b"{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Webhook body must be valid JSON")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Webhook body must be a JSON object")

    existing = db.query(AgentWorkflowWebhookDelivery).filter_by(
        subscription_id=subscription_id, event_id=event_id
    ).first()
    if existing:
        return {"accepted": True, "duplicate": True, "delivery_id": existing.id, "run_id": existing.run_id}

    workflow = db.query(models.AgentWorkflow).filter_by(
        id=item.workflow_id, workspace_id=item.workspace_id, enabled=True
    ).first()
    user = db.query(models.User).filter_by(id=item.created_by_user_id, is_active=True).first()
    if workflow is None or user is None:
        raise HTTPException(status_code=409, detail="Workflow owner or enabled workflow is unavailable")

    delivery = AgentWorkflowWebhookDelivery(
        id=str(uuid.uuid4()), subscription_id=item.id, workflow_id=workflow.id,
        workspace_id=item.workspace_id, event_id=event_id, event_type=event_type,
        payload_json=payload, payload_sha256=hashlib.sha256(raw_body).hexdigest(),
        status="processing",
    )
    db.add(delivery)
    run_id = str(uuid.uuid4())
    run_key = f"webhook:{item.id}:{event_id}"
    run = models.AgentWorkflowRun(
        id=run_id, workflow_id=workflow.id, workspace_id=item.workspace_id,
        created_by_user_id=user.id, idempotency_key=run_key, status="submitting",
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(AgentWorkflowWebhookDelivery).filter_by(
            subscription_id=subscription_id, event_id=event_id
        ).first()
        if existing:
            return {"accepted": True, "duplicate": True, "delivery_id": existing.id, "run_id": existing.run_id}
        raise HTTPException(status_code=409, detail="Webhook event conflicts with an existing delivery")

    task_key = "workflow-" + hashlib.sha256(run_key.encode()).hexdigest()[:48]
    task_payload = TaskCreate(
        title=workflow.name, goal=workflow.goal,
        context={"workflow_id": workflow.id, "workflow_run_id": run_id,
                 "trigger": "webhook", "webhook_event": {"id": event_id, "type": event_type, "payload": payload},
                 "workflow_graph": workflow.graph_json or default_graph(),
                 "workflow_graph_run": True,
                 "workflow_graph_revision": workflow.graph_revision or 1},
        orchestration_enabled=workflow.orchestration_enabled, memory_enabled=workflow.memory_enabled,
        auto_route=False, free_only=workflow.free_only, model=workflow.model_override,
        provider_connection_id=workflow.provider_connection_id, skill_package_id=workflow.skill_package_id,
        budget_limit_usd=workflow.budget_limit_usd, max_steps=workflow.max_steps,
    )
    try:
        task = create_task(workflow.workspace_id, task_payload, task_key, db, user)
        run.task_id = task["id"]
        run.status = task["status"]
        delivery.run_id = run.id
        delivery.status = "accepted"
        delivery.processed_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        db.rollback()
        failed = db.query(AgentWorkflowWebhookDelivery).filter_by(
            subscription_id=subscription_id, event_id=event_id
        ).first()
        failed_run = db.query(models.AgentWorkflowRun).filter_by(id=run_id).first()
        if failed:
            failed.status = "failed"
            failed.error_summary = "Webhook event could not be submitted to the durable agent queue."
            failed.processed_at = datetime.now(timezone.utc)
        if failed_run:
            failed_run.status = "failed"
            failed_run.error_summary = "Webhook event could not be submitted to the durable agent queue."
            failed_run.completed_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(status_code=503, detail="Webhook event could not be queued; inspect delivery history") from exc
    return {"accepted": True, "duplicate": False, "delivery_id": delivery.id, "run_id": run_id, "task_id": task["id"]}
