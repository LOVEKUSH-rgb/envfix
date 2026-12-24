"""Workspace-scoped durable task registry for EnvFix.

This first slice persists work requests and audit events. It deliberately does
not execute model calls or external tools; a worker/runtime comes later.
"""
import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db
from model_router import build_quality_profiles, choose_routed_connection
from free_model_routes import is_currently_free_openrouter_model

router = APIRouter(prefix="/api/workspaces/{workspace_id}/tasks", tags=["agent tasks"])
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}


class TaskCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    goal: str = Field(min_length=10, max_length=20000)
    context: dict[str, Any] = Field(default_factory=dict)
    orchestration_enabled: bool = False
    memory_enabled: bool = False
    memory_limit: int = Field(default=8, ge=1, le=20)
    memory_query: Optional[str] = Field(default=None, max_length=500)
    memory_categories: list[str] = Field(default_factory=list, max_length=7)
    auto_route: bool = False
    free_only: bool = False
    model: Optional[str] = Field(default=None, max_length=120)
    routing_strategy: str = Field(default="cost_optimized", pattern="^(cost_optimized|balanced|quality_first)$")
    provider_connection_id: Optional[str] = Field(default=None, max_length=36)
    skill_package_id: Optional[str] = Field(default=None, max_length=36)
    budget_limit_usd: Optional[float] = Field(default=None, gt=0, le=1000)
    max_steps: int = Field(default=25, ge=1, le=100)

    @field_validator("title", "goal")
    @classmethod
    def text_fields_must_not_be_blank(cls, value: str, info: ValidationInfo) -> str:
        value = value.strip()
        minimum = 3 if info.field_name == "title" else 10
        if len(value) < minimum:
            raise ValueError(f"{info.field_name} must contain at least {minimum} non-space characters")
        return value

    @field_validator("memory_categories")
    @classmethod
    def valid_memory_categories(cls, values: list[str]) -> list[str]:
        allowed = {"general", "project", "decision", "preference", "constraint", "fact", "reference"}
        cleaned = [item.strip().lower() for item in values]
        if len(set(cleaned)) != len(cleaned) or any(item not in allowed for item in cleaned):
            raise ValueError("memory_categories must contain unique supported categories")
        return cleaned

    @field_validator("context")
    @classmethod
    def context_must_be_bounded_json(cls, value: dict[str, Any]) -> dict[str, Any]:
        try:
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ValueError("context must contain JSON-compatible values") from exc
        if len(encoded.encode("utf-8")) > 32768:
            raise ValueError("context must be 32 KB or smaller")
        return value


class TaskEventResponse(BaseModel):
    id: int
    event_type: str
    message: str
    payload: dict[str, Any]
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TaskResponse(BaseModel):
    id: str
    workspace_id: int
    created_by_user_id: int
    provider_connection_id: Optional[str]
    skill_package_id: Optional[str]
    model_override: Optional[str] = None
    free_only: bool = False
    title: str
    goal: str
    status: str
    context: dict[str, Any]
    orchestration_enabled: bool
    memory_enabled: bool = False
    memory_limit: int = 8
    memory_query: Optional[str] = None
    memory_categories: list[str] = Field(default_factory=list)
    budget_limit_usd: Optional[float]
    max_steps: int
    max_attempts: int
    attempt_count: int
    worker_id: Optional[str]
    lease_expires_at: Optional[datetime]
    heartbeat_at: Optional[datetime]
    next_attempt_at: Optional[datetime]
    result: Optional[dict[str, Any]]
    error_summary: Optional[str]
    created_at: datetime
    updated_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    events: list[TaskEventResponse] = Field(default_factory=list)


def _require_workspace_member(db: Session, workspace_id: int, user: models.User) -> None:
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if not membership:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


def _append_event(db, task, event_type, message, actor_user_id=None, payload=None):
    db.add(models.AgentTaskEvent(
        task_id=task.id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        message=message,
        payload=payload or {},
    ))


def _task_response(task, include_events=False):
    result = {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "created_by_user_id": task.created_by_user_id,
        "provider_connection_id": task.provider_connection_id,
        "skill_package_id": task.skill_package_id,
        "model_override": task.model_override,
        "free_only": task.free_only,
        "title": task.title,
        "goal": task.goal,
        "status": task.status,
        "context": task.context_json or {},
        "orchestration_enabled": task.orchestration_enabled,
        "memory_enabled": task.memory_enabled,
        "memory_limit": task.memory_limit,
        "memory_query": task.memory_query,
        "memory_categories": task.memory_categories_json or [],
        "budget_limit_usd": task.budget_limit_usd,
        "max_steps": task.max_steps,
        "max_attempts": task.max_attempts,
        "attempt_count": task.attempt_count,
        "worker_id": task.worker_id,
        "lease_expires_at": task.lease_expires_at,
        "heartbeat_at": task.heartbeat_at,
        "next_attempt_at": task.next_attempt_at,
        "result": task.result_json,
        "error_summary": task.error_summary,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "started_at": task.started_at,
        "completed_at": task.completed_at,
    }
    if include_events:
        result["events"] = [
            {
                "id": event.id,
                "event_type": event.event_type,
                "message": event.message,
                "payload": event.payload or {},
                "created_at": event.created_at,
            }
            for event in sorted(task.events, key=lambda item: item.id)
        ]
    return result


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    workspace_id: int,
    payload: TaskCreate,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Create a durable queued task for the configured execution worker."""
    membership = _require_workspace_member(db, workspace_id, user)

    if payload.free_only and payload.auto_route:
        raise HTTPException(status_code=400, detail="Free-only agent tasks require an explicitly selected OpenRouter connection; automatic routing is not eligible for the free-only guarantee")

    if idempotency_key is not None:
        idempotency_key = idempotency_key.strip()
        if not idempotency_key or len(idempotency_key) > 128:
            raise HTTPException(status_code=400, detail="Idempotency-Key must be 1-128 characters")
        existing = db.query(models.AgentTask).filter(
            models.AgentTask.workspace_id == workspace_id,
            models.AgentTask.idempotency_key == idempotency_key,
        ).first()
        if existing:
            if existing.free_only != payload.free_only:
                raise HTTPException(status_code=409, detail="Idempotency-Key was already used with a different free-only execution policy")
            if payload.free_only and (
                existing.provider_connection_id != payload.provider_connection_id
                or (payload.model and existing.model_override != payload.model.strip())
            ):
                raise HTTPException(status_code=409, detail="Idempotency-Key was already used with a different free-only provider or model")
            return _task_response(existing, include_events=True)
    selected_connection_id = payload.provider_connection_id
    routing_metadata = None
    if payload.auto_route:
        if payload.provider_connection_id:
            raise HTTPException(status_code=400, detail="Choose either auto_route or provider_connection_id, not both")
        if membership.role not in {"owner", "admin"}:
            raise HTTPException(status_code=403, detail="Workspace owner or admin role required to auto-route paid model tasks")
        available_connections = db.query(models.ProviderConnection).filter(
            models.ProviderConnection.workspace_id == workspace_id,
            models.ProviderConnection.is_enabled.is_(True),
        ).all()
        context_text = json.dumps(payload.context, ensure_ascii=False, allow_nan=False)
        prompt_bytes = len((payload.title + "\n" + payload.goal + "\n" + context_text).encode("utf-8"))
        calls = 3 if payload.orchestration_enabled else min(4, payload.max_steps + 1)
        output_tokens = 1024 if payload.orchestration_enabled else 2048
        evaluation_runs = db.query(models.ModelEvaluationRun).filter(
            models.ModelEvaluationRun.workspace_id == workspace_id,
            models.ModelEvaluationRun.status.in_(["completed", "partial"]),
        ).order_by(models.ModelEvaluationRun.created_at.desc()).limit(100).all()
        quality_profiles = build_quality_profiles(evaluation_runs)
        try:
            route = choose_routed_connection(
                available_connections, max(1, prompt_bytes), output_tokens,
                calls=calls, budget_limit_usd=payload.budget_limit_usd,
                strategy=payload.routing_strategy,
                quality_profiles=quality_profiles,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        selected_connection_id = route.connection.id
        routing_metadata = {
            "strategy": payload.routing_strategy,
            "provider": route.connection.provider,
            "model": route.connection.default_model,
            "estimated_cost_usd": route.estimated_cost_usd,
            "estimated_input_tokens": route.estimated_input_tokens,
            "estimated_output_tokens": route.estimated_output_tokens,
            "estimated_calls": route.calls,
            "quality_score": route.quality_score,
            "quality_samples": route.quality_samples,
            "quality_distinct_cases": route.quality_cases,
            "routing_score": route.routing_score,
            "estimate_note": "Planning estimate based on configured prices and UTF-8 byte counts; actual usage is measured after execution. Quality signals use deterministic workspace evaluation checks and are advisory, not guarantees.",
        }

    if payload.free_only and not selected_connection_id:
        raise HTTPException(status_code=400, detail="Free-only agent tasks require an enabled OpenRouter connection")
    if payload.budget_limit_usd is not None and not selected_connection_id:
        raise HTTPException(status_code=400, detail="Select a provider connection or enable auto_route when setting a task budget")
    if payload.skill_package_id and not selected_connection_id:
        raise HTTPException(status_code=400, detail="Select a provider connection or enable auto_route when selecting a skill")
    if selected_connection_id:
        if membership.role not in {"owner", "admin"}:
            raise HTTPException(status_code=403, detail="Workspace owner or admin role required to queue paid model tasks")
        connection = db.query(models.ProviderConnection).filter(
            models.ProviderConnection.id == selected_connection_id,
            models.ProviderConnection.workspace_id == workspace_id,
            models.ProviderConnection.is_enabled.is_(True),
        ).first()
        if not connection:
            raise HTTPException(status_code=404, detail="Enabled provider connection not found")
        model_override = payload.model.strip() if payload.model else None
        if payload.free_only:
            if connection.provider != "openrouter":
                raise HTTPException(status_code=400, detail="Free-only agent tasks currently support verified OpenRouter free models only; no paid fallback is available")
            model_override = model_override or connection.default_model
            try:
                verified_free_model = asyncio.run(is_currently_free_openrouter_model(model_override))
            except HTTPException:
                raise
            if not verified_free_model:
                raise HTTPException(status_code=400, detail="Free-only agent tasks require openrouter/free or a model currently verified as a zero-price :free variant")
        if payload.budget_limit_usd is not None and not payload.free_only and (
            connection.input_cost_per_million_usd is None
            or connection.output_cost_per_million_usd is None
        ):
            raise HTTPException(status_code=400, detail="Configure provider token prices before setting a task budget")
    if payload.skill_package_id:
        skill = db.query(models.SkillPackage).filter(
            models.SkillPackage.id == payload.skill_package_id,
            models.SkillPackage.workspace_id == workspace_id,
            models.SkillPackage.enabled.is_(True),
        ).first()
        if not skill:
            raise HTTPException(status_code=404, detail="Enabled workspace skill not found")

    task = models.AgentTask(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        created_by_user_id=user.id,
        provider_connection_id=selected_connection_id,
        skill_package_id=payload.skill_package_id,
        model_override=model_override if selected_connection_id else None,
        free_only=payload.free_only,
        title=payload.title.strip(),
        goal=payload.goal.strip(),
        status="queued",
        context_json=payload.context,
        orchestration_enabled=payload.orchestration_enabled,
        memory_enabled=payload.memory_enabled,
        memory_limit=payload.memory_limit,
        memory_query=payload.memory_query.strip() if payload.memory_query else None,
        memory_categories_json=payload.memory_categories,
        budget_limit_usd=payload.budget_limit_usd,
        max_steps=payload.max_steps,
        max_attempts=1 if selected_connection_id else 3,
        idempotency_key=idempotency_key,
    )
    try:
        db.add(task)
        db.flush()
        _append_event(
            db, task, "task.created", "Task added to the execution queue.",
            actor_user_id=user.id,
            payload={"status": "queued", "max_steps": task.max_steps, "orchestration_enabled": task.orchestration_enabled, "free_only": task.free_only, "model": task.model_override, "routing": routing_metadata},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        if idempotency_key:
            existing = db.query(models.AgentTask).filter(
                models.AgentTask.workspace_id == workspace_id,
                models.AgentTask.idempotency_key == idempotency_key,
            ).first()
            if existing:
                return _task_response(existing, include_events=True)
        raise HTTPException(status_code=409, detail="Task conflicts with an existing request")

    db.refresh(task)
    return _task_response(task, include_events=True)


@router.get("", response_model=list[TaskResponse])
def list_tasks(
    workspace_id: int,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    tasks = db.query(models.AgentTask).filter(
        models.AgentTask.workspace_id == workspace_id
    ).order_by(models.AgentTask.created_at.desc()).offset(offset).limit(limit).all()
    return [_task_response(task) for task in tasks]


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    workspace_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.workspace_id == workspace_id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return _task_response(task, include_events=True)


@router.post("/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    workspace_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    _require_workspace_member(db, workspace_id, user)
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.workspace_id == workspace_id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    previous_status = task.status
    if task.status == "queued":
        task.status = "cancelled"
        task.completed_at = datetime.now(timezone.utc)
    elif task.status == "running":
        task.status = "cancel_requested"
    elif task.status == "waiting_approval":
        task.status = "cancelled"
        task.completed_at = datetime.now(timezone.utc)
    elif task.status in TERMINAL_STATUSES or task.status == "cancel_requested":
        return _task_response(task, include_events=True)
    else:
        raise HTTPException(status_code=409, detail=f"Task cannot be cancelled from status '{task.status}'")

    _append_event(
        db, task,
        "task.cancel_requested" if task.status == "cancel_requested" else "task.cancelled",
        "Cancellation requested." if task.status == "cancel_requested" else "Queued task cancelled.",
        actor_user_id=user.id,
        payload={"previous_status": previous_status, "status": task.status},
    )
    db.commit()
    db.refresh(task)
    return _task_response(task, include_events=True)



@router.get("/{task_id}/checkpoints")
def list_task_checkpoints(
    workspace_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """List persisted workflow steps for an authorized workspace task."""
    _require_workspace_member(db, workspace_id, user)
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.workspace_id == workspace_id,
    ).first()
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    checkpoints = db.query(models.AgentTaskCheckpoint).filter(
        models.AgentTaskCheckpoint.task_id == task_id,
        models.AgentTaskCheckpoint.status == "completed",
    ).order_by(
        models.AgentTaskCheckpoint.step_index.asc(),
        models.AgentTaskCheckpoint.id.asc(),
    ).all()
    return [
        {
            "step_key": item.step_key,
            "step_index": item.step_index,
            "status": item.status,
            "output": item.output_json,
            "output_digest": item.output_digest,
            "created_by_attempt": item.created_by_attempt,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }
        for item in checkpoints
    ]
