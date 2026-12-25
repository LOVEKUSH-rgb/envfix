"""Durable recurring workflow scheduler.

Only normal AgentTask records are enqueued here. The existing worker remains
responsible for execution, leases, checkpoints, cancellation and spend policy.
"""
import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

import models
from execution_routes import TaskCreate, create_task

logger = logging.getLogger("envfix.workflow_scheduler")


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _submit_pending_schedule_runs(db):
    pending = db.query(models.AgentWorkflowRun).filter(
        models.AgentWorkflowRun.status == "submitting",
        models.AgentWorkflowRun.idempotency_key.like("schedule:%"),
        models.AgentWorkflowRun.task_id.is_(None),
    ).order_by(models.AgentWorkflowRun.created_at.asc()).limit(20).all()
    submitted = 0
    for run in pending:
        workflow = db.query(models.AgentWorkflow).filter(
            models.AgentWorkflow.id == run.workflow_id,
            models.AgentWorkflow.workspace_id == run.workspace_id,
        ).first()
        user = db.query(models.User).filter(models.User.id == run.created_by_user_id).first()
        if workflow is None or user is None:
            run.status = "failed"
            run.error_summary = "Scheduled workflow or owner is no longer available."
            run.completed_at = datetime.now(timezone.utc)
            db.commit()
            continue
        digest = hashlib.sha256((workflow.id + ":" + run.idempotency_key).encode("utf-8")).hexdigest()[:48]
        from workflow_graph import default_graph
        payload = TaskCreate(
            title=workflow.name,
            goal=workflow.goal,
            context={"workflow_id": workflow.id, "workflow_run_id": run.id, "trigger": "schedule",
                     "workflow_graph": workflow.graph_json or default_graph(),
                     "workflow_graph_run": True,
                     "workflow_graph_revision": workflow.graph_revision or 1},
            orchestration_enabled=workflow.orchestration_enabled,
            memory_enabled=workflow.memory_enabled,
            auto_route=False,
            free_only=workflow.free_only,
            model=workflow.model_override,
            provider_connection_id=workflow.provider_connection_id,
            skill_package_id=workflow.skill_package_id,
            budget_limit_usd=workflow.budget_limit_usd,
            max_steps=workflow.max_steps,
        )
        try:
            task = create_task(run.workspace_id, payload, "workflow-" + digest, db, user)
            run.task_id = task["id"]
            run.status = task["status"]
            if task["status"] in {"succeeded", "failed", "cancelled"}:
                run.completed_at = task.get("completed_at") or datetime.now(timezone.utc)
            db.commit()
            submitted += 1
        except Exception as exc:
            db.rollback()
            failed = db.query(models.AgentWorkflowRun).filter(
                models.AgentWorkflowRun.id == run.id
            ).first()
            if failed:
                failed.status = "failed"
                failed.error_summary = "Scheduled workflow could not be submitted; review its provider and skill configuration."
                failed.completed_at = datetime.now(timezone.utc)
                db.commit()
            logger.warning("Scheduled workflow submission failed (%s)", type(exc).__name__)
    return submitted


def schedule_workflows_once(db):
    """Claim due occurrences atomically and submit recoverable durable runs."""
    now = datetime.now(timezone.utc)
    due = db.query(models.AgentWorkflowSchedule).filter(
        models.AgentWorkflowSchedule.enabled.is_(True),
        models.AgentWorkflowSchedule.next_run_at <= now,
    ).order_by(models.AgentWorkflowSchedule.next_run_at.asc()).limit(20).all()
    for schedule in due:
        due_at = _utc(schedule.next_run_at)
        due_key = due_at.isoformat()
        claimed = db.query(models.AgentWorkflowSchedule).filter(
            models.AgentWorkflowSchedule.id == schedule.id,
            models.AgentWorkflowSchedule.enabled.is_(True),
            models.AgentWorkflowSchedule.next_run_at == schedule.next_run_at,
        ).update({
            models.AgentWorkflowSchedule.next_run_at: now.replace(microsecond=0) + timedelta(minutes=schedule.interval_minutes),
            models.AgentWorkflowSchedule.last_run_at: now,
        }, synchronize_session=False)
        if claimed != 1:
            db.rollback()
            continue
        run = models.AgentWorkflowRun(
            id=str(uuid.uuid4()), workflow_id=schedule.workflow_id,
            workspace_id=schedule.workspace_id, created_by_user_id=schedule.created_by_user_id,
            idempotency_key="schedule:" + schedule.id + ":" + due_key,
            status="submitting",
        )
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return _submit_pending_schedule_runs(db)
