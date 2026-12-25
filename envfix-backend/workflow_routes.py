"""Workspace-scoped reusable agent workflows with durable run history."""
import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db
from execution_routes import TaskCreate, create_task

router = APIRouter(prefix="/api/workspaces/{workspace_id}/workflows", tags=["agent workflows"])


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=500)
    goal: str = Field(min_length=10, max_length=20000)
    provider_connection_id: str = Field(min_length=1, max_length=36)
    skill_package_id: Optional[str] = Field(default=None, max_length=36)
    model_override: Optional[str] = Field(default=None, max_length=120)
    free_only: bool = False
    budget_limit_usd: Optional[float] = Field(default=None, gt=0, le=1000)
    max_steps: int = Field(default=25, ge=1, le=100)
    orchestration_enabled: bool = False
    memory_enabled: bool = False

    @field_validator("name", "goal")
    @classmethod
    def non_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str) -> str:
        return value.strip()


class WorkflowUpdate(BaseModel):
    enabled: bool


class WorkflowScheduleInput(BaseModel):
    interval_minutes: int = Field(ge=15, le=43200)
    enabled: bool = True


def _schedule_response(item: models.AgentWorkflowSchedule):
    return {"id": item.id, "workflow_id": item.workflow_id, "workspace_id": item.workspace_id, "interval_minutes": item.interval_minutes, "enabled": item.enabled, "next_run_at": item.next_run_at, "last_run_at": item.last_run_at, "created_at": item.created_at, "updated_at": item.updated_at}


def _membership(db: Session, workspace_id: int, user: models.User):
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


def _workflow_response(item: models.AgentWorkflow):
    return {
        "id": item.id, "workspace_id": item.workspace_id,
        "created_by_user_id": item.created_by_user_id,
        "name": item.name, "description": item.description, "goal": item.goal,
        "provider_connection_id": item.provider_connection_id,
        "skill_package_id": item.skill_package_id, "model_override": item.model_override,
        "free_only": item.free_only, "budget_limit_usd": item.budget_limit_usd,
        "max_steps": item.max_steps, "orchestration_enabled": item.orchestration_enabled,
        "memory_enabled": item.memory_enabled, "enabled": item.enabled,
        "created_at": item.created_at, "updated_at": item.updated_at,
    }


def _run_response(db: Session, run: models.AgentWorkflowRun):
    task = db.query(models.AgentTask).filter(models.AgentTask.id == run.task_id).first() if run.task_id else None
    status = task.status if task else run.status
    if task and run.status != status:
        run.status = status
        if status in {"succeeded", "failed", "cancelled"}:
            run.completed_at = task.completed_at or datetime.now(timezone.utc)
        db.add(run)
    return {
        "id": run.id, "workflow_id": run.workflow_id, "workspace_id": run.workspace_id,
        "created_by_user_id": run.created_by_user_id, "task_id": run.task_id,
        "idempotency_key": run.idempotency_key, "status": status,
        "error_summary": task.error_summary if task else run.error_summary,
        "created_at": run.created_at, "completed_at": task.completed_at if task else run.completed_at,
        "task": ({
            "id": task.id, "status": task.status, "result": task.result_json,
            "error_summary": task.error_summary, "created_at": task.created_at,
            "completed_at": task.completed_at,
            "events": [{
                "id": event.id, "event_type": event.event_type, "message": event.message,
                "payload": event.payload or {}, "created_at": event.created_at,
            } for event in sorted(task.events, key=lambda event: event.id)[-100:]],
        } if task else None),
    }


@router.get("")
def list_workflows(workspace_id: int, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    items = db.query(models.AgentWorkflow).filter(
        models.AgentWorkflow.workspace_id == workspace_id
    ).order_by(models.AgentWorkflow.updated_at.desc(), models.AgentWorkflow.id.asc()).limit(100).all()
    return [_workflow_response(item) for item in items]


@router.post("", status_code=201)
def create_workflow(workspace_id: int, payload: WorkflowCreate, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    connection = db.query(models.ProviderConnection).filter(
        models.ProviderConnection.id == payload.provider_connection_id,
        models.ProviderConnection.workspace_id == workspace_id,
        models.ProviderConnection.is_enabled.is_(True),
    ).first()
    if connection is None:
        raise HTTPException(status_code=404, detail="Enabled workspace provider connection not found")
    if payload.free_only and connection.provider != "openrouter":
        raise HTTPException(status_code=400, detail="Free-only workflows require an OpenRouter connection; no paid fallback is available")
    if payload.budget_limit_usd is not None and not payload.free_only and (
        connection.input_cost_per_million_usd is None or connection.output_cost_per_million_usd is None
    ):
        raise HTTPException(status_code=400, detail="Configure provider token prices before setting a workflow budget")
    if payload.skill_package_id:
        skill = db.query(models.SkillPackage).filter(
            models.SkillPackage.id == payload.skill_package_id,
            models.SkillPackage.workspace_id == workspace_id,
            models.SkillPackage.enabled.is_(True),
        ).first()
        if skill is None:
            raise HTTPException(status_code=404, detail="Enabled workspace skill not found")
    item = models.AgentWorkflow(
        id=str(uuid.uuid4()), workspace_id=workspace_id, created_by_user_id=user.id,
        updated_by_user_id=user.id, name=payload.name, description=payload.description,
        goal=payload.goal, provider_connection_id=connection.id,
        skill_package_id=payload.skill_package_id,
        model_override=payload.model_override.strip() if payload.model_override else None,
        free_only=payload.free_only, budget_limit_usd=payload.budget_limit_usd,
        max_steps=payload.max_steps, orchestration_enabled=payload.orchestration_enabled,
        memory_enabled=payload.memory_enabled, enabled=True,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="A workflow with this name already exists in the workspace") from exc
    db.refresh(item)
    return _workflow_response(item)


@router.patch("/{workflow_id}")
def update_workflow(workspace_id: int, workflow_id: str, payload: WorkflowUpdate, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    item = db.query(models.AgentWorkflow).filter(
        models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id
    ).with_for_update().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    item.enabled = payload.enabled
    if not payload.enabled:
        schedule = db.query(models.AgentWorkflowSchedule).filter(
            models.AgentWorkflowSchedule.workflow_id == workflow_id,
            models.AgentWorkflowSchedule.workspace_id == workspace_id,
        ).first()
        if schedule:
            schedule.enabled = False
    item.updated_by_user_id = user.id
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return _workflow_response(item)


@router.post("/{workflow_id}/runs", status_code=201)
def run_workflow(
    workspace_id: int, workflow_id: str,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db), user: models.User = Depends(current_user),
):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    item = db.query(models.AgentWorkflow).filter(
        models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id
    ).with_for_update().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if not item.enabled:
        raise HTTPException(status_code=409, detail="This workflow is disabled")
    key = (idempotency_key or str(uuid.uuid4())).strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=400, detail="Idempotency-Key must contain 1-128 characters")
    existing = db.query(models.AgentWorkflowRun).filter(
        models.AgentWorkflowRun.workflow_id == workflow_id,
        models.AgentWorkflowRun.idempotency_key == key,
    ).first()
    if existing:
        return _run_response(db, existing)

    run_id = str(uuid.uuid4())
    run = models.AgentWorkflowRun(
        id=run_id, workflow_id=item.id, workspace_id=workspace_id,
        created_by_user_id=user.id, idempotency_key=key, status="submitting",
    )
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(models.AgentWorkflowRun).filter(
            models.AgentWorkflowRun.workflow_id == workflow_id,
            models.AgentWorkflowRun.idempotency_key == key,
        ).first()
        if existing:
            return _run_response(db, existing)
        raise HTTPException(status_code=409, detail="Workflow run conflicts with an existing request")

    digest = hashlib.sha256((workflow_id + ":" + key).encode("utf-8")).hexdigest()[:48]
    task_payload = TaskCreate(
        title=item.name,
        goal=item.goal,
        context={"workflow_id": item.id, "workflow_run_id": run_id,
                 "workflow_graph": item.graph_json or __import__("workflow_graph").default_graph(),
                 "workflow_graph_run": True,
                 "workflow_graph_revision": item.graph_revision or 1},
        orchestration_enabled=item.orchestration_enabled,
        memory_enabled=item.memory_enabled,
        auto_route=False,
        free_only=item.free_only,
        model=item.model_override,
        provider_connection_id=item.provider_connection_id,
        skill_package_id=item.skill_package_id,
        budget_limit_usd=item.budget_limit_usd,
        max_steps=item.max_steps,
    )
    try:
        task = create_task(workspace_id, task_payload, "workflow-" + digest, db, user)
        run.task_id = task["id"]
        run.status = task["status"]
        if task["status"] in {"succeeded", "failed", "cancelled"}:
            run.completed_at = task.get("completed_at") or datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return _run_response(db, run)
    except HTTPException as exc:
        db.rollback()
        failed = db.query(models.AgentWorkflowRun).filter_by(id=run_id).first()
        if failed:
            failed.status = "failed"
            failed.error_summary = str(exc.detail)[:500]
            failed.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise
    except Exception:
        db.rollback()
        failed = db.query(models.AgentWorkflowRun).filter_by(id=run_id).first()
        if failed:
            failed.status = "failed"
            failed.error_summary = "Workflow could not be submitted to the durable task queue."
            failed.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise



class WorkflowGraphInput(BaseModel):
    revision: int = Field(ge=1)
    graph: dict

    @field_validator("graph")
    @classmethod
    def valid_graph(cls, value):
        from workflow_graph import validate_graph
        try:
            return validate_graph(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc


def _graph_response(item):
    from workflow_graph import default_graph
    return {"workflow_id": item.id, "revision": item.graph_revision or 1, "graph": item.graph_json or default_graph()}


@router.get("/{workflow_id}/graph")
def get_workflow_graph(workspace_id: int, workflow_id: str, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    item = db.query(models.AgentWorkflow).filter_by(id=workflow_id, workspace_id=workspace_id).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return _graph_response(item)


@router.put("/{workflow_id}/graph")
def save_workflow_graph(workspace_id: int, workflow_id: str, payload: WorkflowGraphInput,
                        db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    item = db.query(models.AgentWorkflow).filter_by(id=workflow_id, workspace_id=workspace_id).with_for_update().first()
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    revision = item.graph_revision or 1
    if payload.revision != revision:
        raise HTTPException(status_code=409, detail="Workflow graph changed since it was loaded. Refresh before saving.")
    item.graph_json = payload.graph
    item.graph_revision = revision + 1
    item.updated_by_user_id = user.id
    item.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return _graph_response(item)


@router.get("/{workflow_id}/schedule")
def get_workflow_schedule(workspace_id: int, workflow_id: str, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    workflow = db.query(models.AgentWorkflow.id).filter(models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id).first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    item = db.query(models.AgentWorkflowSchedule).filter(models.AgentWorkflowSchedule.workflow_id == workflow_id, models.AgentWorkflowSchedule.workspace_id == workspace_id).first()
    return _schedule_response(item) if item else None


@router.put("/{workflow_id}/schedule")
def save_workflow_schedule(workspace_id: int, workflow_id: str, payload: WorkflowScheduleInput, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    workflow = db.query(models.AgentWorkflow).filter(models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id).with_for_update().first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if payload.enabled and not workflow.enabled:
        raise HTTPException(status_code=409, detail="Enable the workflow before enabling its schedule")
    now = datetime.now(timezone.utc)
    item = db.query(models.AgentWorkflowSchedule).filter(models.AgentWorkflowSchedule.workflow_id == workflow_id, models.AgentWorkflowSchedule.workspace_id == workspace_id).with_for_update().first()
    if item is None:
        item = models.AgentWorkflowSchedule(id=str(uuid.uuid4()), workflow_id=workflow_id, workspace_id=workspace_id, interval_minutes=payload.interval_minutes, enabled=payload.enabled, next_run_at=now + timedelta(minutes=payload.interval_minutes), created_by_user_id=user.id)
        db.add(item)
    else:
        item.interval_minutes = payload.interval_minutes
        item.enabled = payload.enabled
        item.next_run_at = now + timedelta(minutes=payload.interval_minutes)
        item.updated_at = now
    db.commit()
    db.refresh(item)
    return _schedule_response(item)


@router.delete("/{workflow_id}/schedule", status_code=204)
def delete_workflow_schedule(workspace_id: int, workflow_id: str, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _membership(db, workspace_id, user)
    _admin(membership)
    workflow = db.query(models.AgentWorkflow.id).filter(models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id).first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    item = db.query(models.AgentWorkflowSchedule).filter(models.AgentWorkflowSchedule.workflow_id == workflow_id, models.AgentWorkflowSchedule.workspace_id == workspace_id).first()
    if item:
        db.delete(item)
        db.commit()
    return None


@router.get("/{workflow_id}/metrics")
def workflow_metrics(workspace_id: int, workflow_id: str, days: int = Query(default=30, ge=1, le=90), db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    """Return bounded, payload-free operational metrics for one workspace workflow."""
    _membership(db, workspace_id, user)
    workflow = db.query(models.AgentWorkflow.id).filter(models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id).first()
    if workflow is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(days=days)
    base_query = db.query(models.AgentWorkflowRun).filter(models.AgentWorkflowRun.workflow_id == workflow_id, models.AgentWorkflowRun.workspace_id == workspace_id, models.AgentWorkflowRun.created_at >= window_start)
    total_runs = base_query.count()
    runs = base_query.order_by(models.AgentWorkflowRun.created_at.desc(), models.AgentWorkflowRun.id.desc()).limit(500).all()
    task_ids = [run.task_id for run in runs if run.task_id]
    tasks = db.query(models.AgentTask).filter(models.AgentTask.id.in_(task_ids)).all() if task_ids else []
    tasks_by_id = {task.id: task for task in tasks}
    status_counts, total_attempts, durations = {}, 0, []
    for run in runs:
        task = tasks_by_id.get(run.task_id)
        status = task.status if task else run.status
        status_counts[status] = status_counts.get(status, 0) + 1
        if task:
            total_attempts += max(0, int(task.attempt_count or 0))
            if task.started_at and task.completed_at:
                started, completed = task.started_at, task.completed_at
                if started.tzinfo is None: started = started.replace(tzinfo=timezone.utc)
                if completed.tzinfo is None: completed = completed.replace(tzinfo=timezone.utc)
                elapsed = (completed - started).total_seconds()
                if elapsed >= 0: durations.append(elapsed)
    terminal_runs = sum(status_counts.get(s, 0) for s in ("succeeded", "failed", "cancelled"))
    successful_runs = status_counts.get("succeeded", 0)
    event_counts, open_dead_letters = {}, 0
    if task_ids:
        event_rows = db.query(models.AgentTaskEvent.event_type, func.count(models.AgentTaskEvent.id)).filter(models.AgentTaskEvent.task_id.in_(task_ids)).group_by(models.AgentTaskEvent.event_type).all()
        event_counts = {event_type: count for event_type, count in event_rows}
        open_dead_letters = db.query(models.AgentTaskDeadLetter).filter(models.AgentTaskDeadLetter.workspace_id == workspace_id, models.AgentTaskDeadLetter.task_id.in_(task_ids), models.AgentTaskDeadLetter.status == "open").count()
    return {
        "window_days": days, "window_start": window_start, "generated_at": now,
        "total_runs": total_runs, "sampled_runs": len(runs), "truncated": total_runs > len(runs),
        "status_counts": status_counts, "terminal_runs": terminal_runs, "successful_runs": successful_runs,
        "failed_runs": status_counts.get("failed", 0), "cancelled_runs": status_counts.get("cancelled", 0),
        "success_rate": round(successful_runs / terminal_runs, 4) if terminal_runs else None,
        "average_duration_seconds": round(sum(durations) / len(durations), 2) if durations else None,
        "total_attempts": total_attempts, "open_dead_letters": open_dead_letters, "event_counts": event_counts,
    }


@router.get("/{workflow_id}/runs")
def list_workflow_runs(workspace_id: int, workflow_id: str, limit: int = 50, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    _membership(db, workspace_id, user)
    item = db.query(models.AgentWorkflow.id).filter(
        models.AgentWorkflow.id == workflow_id, models.AgentWorkflow.workspace_id == workspace_id
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    safe_limit = max(1, min(limit, 100))
    runs = db.query(models.AgentWorkflowRun).filter(
        models.AgentWorkflowRun.workflow_id == workflow_id,
        models.AgentWorkflowRun.workspace_id == workspace_id,
    ).order_by(models.AgentWorkflowRun.created_at.desc(), models.AgentWorkflowRun.id.desc()).limit(safe_limit).all()
    result = [_run_response(db, run) for run in runs]
    db.commit()
    return result
