"""Workspace-scoped task retry and event-history controls."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

import models
from auth_routes import current_user
from database import get_db

router = APIRouter(prefix="/api/workspaces/{workspace_id}/tasks", tags=["agent tasks"])


class ApprovalDecision(BaseModel):
    decision: str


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


@router.get("/dead-letters")
def list_dead_letters(
    workspace_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: models.User = Depends(current_user),
):
    """List recent dead-letter receipts for workspace owners/admins."""
    membership = _member(db, workspace_id, user)
    if membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Workspace owner or admin role required")
    rows = db.query(models.AgentTaskDeadLetter).filter(
        models.AgentTaskDeadLetter.workspace_id == workspace_id
    ).order_by(models.AgentTaskDeadLetter.created_at.desc(), models.AgentTaskDeadLetter.id.desc()).limit(limit).all()
    task_ids = [row.task_id for row in rows]
    tasks = {task.id: task for task in db.query(models.AgentTask).filter(
        models.AgentTask.workspace_id == workspace_id, models.AgentTask.id.in_(task_ids)
    ).all()} if task_ids else {}
    return [{
        "id": row.id, "task_id": row.task_id,
        "task_title": tasks[row.task_id].title if row.task_id in tasks else "Deleted task",
        "failure_reason": row.failure_reason, "failure_source": row.failure_source,
        "attempt_count": row.attempt_count, "status": row.status,
        "created_at": row.created_at, "updated_at": row.updated_at,
    } for row in rows]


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
    dead_letter = db.query(models.AgentTaskDeadLetter).filter(
        models.AgentTaskDeadLetter.task_id == task.id,
        models.AgentTaskDeadLetter.workspace_id == workspace_id,
        models.AgentTaskDeadLetter.status == "open",
    ).with_for_update().first()
    if dead_letter is not None:
        dead_letter.status = "retried"
        dead_letter.updated_at = datetime.now(timezone.utc)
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


@router.get("/{task_id}/approvals")
def list_task_approvals(workspace_id: int, task_id: str, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _member(db, workspace_id, user)
    task = db.query(models.AgentTask).filter(models.AgentTask.id == task_id, models.AgentTask.workspace_id == workspace_id).first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.created_by_user_id != user.id and membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only the task creator or a workspace admin can inspect approvals")
    approvals = db.query(models.AgentTaskApproval).filter(models.AgentTaskApproval.task_id == task_id, models.AgentTaskApproval.workspace_id == workspace_id).order_by(models.AgentTaskApproval.created_at.asc()).all()
    return [{"id": a.id, "step_key": a.step_key, "tool_name": a.tool_name, "arguments": a.arguments_json, "summary": a.summary, "status": a.status, "requested_by_user_id": a.requested_by_user_id, "decided_by_user_id": a.decided_by_user_id, "created_at": a.created_at, "decided_at": a.decided_at} for a in approvals]


@router.post("/{task_id}/approvals/{approval_id}/decision")
def decide_task_approval(workspace_id: int, task_id: str, approval_id: str, decision: ApprovalDecision, db: Session = Depends(get_db), user: models.User = Depends(current_user)):
    membership = _member(db, workspace_id, user)
    if decision.decision not in {"approve", "reject"}:
        raise HTTPException(status_code=422, detail="Decision must be approve or reject")
    task = db.query(models.AgentTask).filter(models.AgentTask.id == task_id, models.AgentTask.workspace_id == workspace_id).with_for_update().first()
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if task.created_by_user_id != user.id and membership.role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only the task creator or a workspace admin can decide this approval")
    if task.status != "waiting_approval":
        raise HTTPException(status_code=409, detail="Task is not waiting for an approval decision")
    approval = db.query(models.AgentTaskApproval).filter(models.AgentTaskApproval.id == approval_id, models.AgentTaskApproval.task_id == task_id, models.AgentTaskApproval.workspace_id == workspace_id).with_for_update().first()
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail="This approval has already been decided")
    now = datetime.now(timezone.utc)
    approval.status = "approved" if decision.decision == "approve" else "rejected"
    approval.decided_by_user_id = user.id
    approval.decided_at = now
    task.status = "queued"
    task.result_json = None
    task.completed_at = None
    task.error_summary = None
    task.next_attempt_at = None
    task.worker_id = None
    task.lease_expires_at = None
    task.heartbeat_at = now
    db.add(models.AgentTaskEvent(task_id=task.id, actor_user_id=user.id, event_type="approval." + approval.status, message="Workspace member " + approval.status + " the requested agent action.", payload={"approval_id": approval.id, "tool_name": approval.tool_name, "step_key": approval.step_key}))
    db.add(models.AgentTaskEvent(task_id=task.id, actor_user_id=user.id, event_type="task.requeued_after_approval", message="Task returned to the queue after an approval decision.", payload={"approval_id": approval.id, "decision": approval.status}))
    db.commit()
    return {"id": approval.id, "status": approval.status, "task_status": task.status}
