"""Workspace-scoped task retry and event-history controls."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/tasks", tags=["agent tasks"])


class TaskEventItem(BaseModel):
    id: int
    event_type: str
    message: str
    payload: dict
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


def assert_task_not_cancelled(db: Session, task_id: str) -> None:
    """Raise when a running task has a persisted cancellation request."""
    task = db.query(models.AgentTask.status).filter(models.AgentTask.id == task_id).first()
    # The worker always supplies a persisted task ID. Keep direct executor
    # unit/integration callers that do not persist a task backward-compatible.
    if task is not None and task[0] in {"cancel_requested", "cancelled"}:
        raise RuntimeError("Task cancellation requested")


def _member(db, workspace_id, user):
    membership = db.query(models.OrganizationMembership).filter(
        models.OrganizationMembership.org_id == workspace_id,
        models.OrganizationMembership.user_id == user.id,
    ).first()
    if membership is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return membership


@router.post("/{task_id}/retry")
def retry_failed_task(
    workspace_id: int,
    task_id: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Explicitly requeue a failed task; retry is never automatic from this endpoint."""
    membership = _member(db, workspace_id, user)
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.workspace_id == workspace_id,
    ).with_for_update().first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.created_by_user_id != user.id and membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only the task creator or a workspace admin can retry this task")
    if task.status != "failed":
        raise HTTPException(status_code=409, detail="Only failed tasks can be retried")
    previous_attempts = task.attempt_count
    task.status = "queued"
    task.attempt_count = 0
    task.next_attempt_at = None
    task.error_summary = None
    task.result_json = None
    task.completed_at = None
    task.worker_id = None
    task.lease_expires_at = None
    task.heartbeat_at = None
    db.add(models.AgentTaskEvent(
        task_id=task.id,
        actor_user_id=user.id,
        event_type="task.retried",
        message="Task manually requeued by a workspace member.",
        payload={"previous_attempt_count": previous_attempts, "status": "queued"},
    ))
    db.commit()
    db.refresh(task)
    return {"id": task.id, "status": task.status, "attempt_count": task.attempt_count}


@router.get("/{task_id}/events", response_model=list[TaskEventItem])
def list_task_events(
    workspace_id: int,
    task_id: str,
    after_id: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """Read an ordered page of append-only task events using an ID cursor."""
    _member(db, workspace_id, user)
    task_exists = db.query(models.AgentTask.id).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.workspace_id == workspace_id,
    ).first()
    if task_exists is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return db.query(models.AgentTaskEvent).filter(
        models.AgentTaskEvent.task_id == task_id,
        models.AgentTaskEvent.id > after_id,
    ).order_by(models.AgentTaskEvent.id.asc()).limit(limit).all()
