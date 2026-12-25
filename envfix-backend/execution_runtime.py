"""Durable task lease primitives.

This module owns queue claiming, heartbeats, retries and terminal transitions.
It intentionally does not choose a model or execute user-provided skill code.
A trusted application-level executor must be supplied to run_task_once().
"""
from datetime import datetime, timedelta, timezone
import uuid
from typing import Any, Callable, Optional

import json
import re

from sqlalchemy import or_, update
from sqlalchemy.orm import Session

import models


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _event(db: Session, task: models.AgentTask, event_type: str, message: str, payload=None):
    db.add(models.AgentTaskEvent(
        task_id=task.id,
        event_type=event_type,
        message=message,
        payload=payload or {},
    ))


def claim_next_task(
    db: Session,
    worker_id: str,
    lease_seconds: int = 90,
    require_provider_connection: bool = False,
) -> Optional[models.AgentTask]:
    """Atomically claim the oldest eligible queued task.

    PostgreSQL workers use SELECT FOR UPDATE SKIP LOCKED. The conditional UPDATE
    is also a compare-and-set guard for SQLite and other databases that ignore
    row-level locking.
    """
    if not worker_id or len(worker_id) > 128:
        raise ValueError("worker_id must contain 1-128 characters")
    if lease_seconds < 10 or lease_seconds > 3600:
        raise ValueError("lease_seconds must be between 10 and 3600")

    now = utcnow()
    eligible = [
        models.AgentTask.status == "queued",
        or_(models.AgentTask.next_attempt_at.is_(None), models.AgentTask.next_attempt_at <= now),
    ]
    if require_provider_connection:
        eligible.append(models.AgentTask.provider_connection_id.is_not(None))
    candidate = (
        db.query(models.AgentTask)
        .filter(*eligible)
        .order_by(models.AgentTask.created_at.asc(), models.AgentTask.id.asc())
        .with_for_update(skip_locked=True)
        .first()
    )
    if candidate is None:
        return None

    result = db.execute(
        update(models.AgentTask)
        .where(
            models.AgentTask.id == candidate.id,
            models.AgentTask.status == "queued",
            or_(models.AgentTask.next_attempt_at.is_(None), models.AgentTask.next_attempt_at <= now),
            *([models.AgentTask.provider_connection_id.is_not(None)] if require_provider_connection else []),
        )
        .values(
            status="running",
            worker_id=worker_id,
            attempt_count=models.AgentTask.attempt_count + 1,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            heartbeat_at=now,
            started_at=candidate.started_at or now,
            updated_at=now,
        ).execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        db.rollback()
        return None

    _event(db, candidate, "task.claimed", "Worker claimed task.", {
        "worker_id": worker_id,
        "attempt": candidate.attempt_count + 1,
        "lease_expires_at": (now + timedelta(seconds=lease_seconds)).isoformat(),
    })
    db.commit()
    db.expire_all()
    return db.query(models.AgentTask).filter(models.AgentTask.id == candidate.id).first()


def heartbeat_task(
    db: Session,
    task_id: str,
    worker_id: str,
    lease_seconds: int = 90,
) -> bool:
    if lease_seconds < 10 or lease_seconds > 3600:
        raise ValueError("lease_seconds must be between 10 and 3600")
    now = utcnow()
    result = db.execute(
        update(models.AgentTask)
        .where(
            models.AgentTask.id == task_id,
            models.AgentTask.worker_id == worker_id,
            models.AgentTask.status.in_(["running", "cancel_requested"]),
        )
        .values(
            heartbeat_at=now,
            lease_expires_at=now + timedelta(seconds=lease_seconds),
            updated_at=now,
        )
    )
    db.commit()
    return result.rowcount == 1


def complete_task(
    db: Session,
    task_id: str,
    worker_id: str,
    result_json: dict[str, Any],
) -> bool:
    if not isinstance(result_json, dict):
        raise TypeError("result_json must be a JSON object")
    encoded_result = json.dumps(result_json, ensure_ascii=False)
    if len(encoded_result.encode("utf-8")) > 65536:
        raise ValueError("task result must be 64 KB or smaller")
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.worker_id == worker_id,
        models.AgentTask.status.in_(["running", "cancel_requested"]),
    ).with_for_update().first()
    if task is None:
        return False

    now = utcnow()
    cancelled = task.status == "cancel_requested"
    previous_status = task.status
    waiting_approval = result_json.get("__task_status") == "waiting_approval" and not cancelled
    explicit_failure = result_json.get("__task_status") == "failed" and not cancelled
    if waiting_approval:
        task.status = "waiting_approval"
        task.result_json = None
        task.completed_at = None
        approval_id = result_json.get("approval_id")
        _event(db, task, "task.waiting_approval", "Agent paused and is waiting for a human approval decision.", {"approval_id": str(approval_id)[:36]} if approval_id else {})
    elif explicit_failure:
        task.status = "failed"
        task.result_json = None
        task.error_summary = _safe_error_summary(result_json.get("error_summary") or "Task stopped at a rejected approval gate.")
        task.completed_at = now
        _event(db, task, "task.failed", "Task stopped after an explicit workflow approval rejection.", {"previous_status": previous_status})
    else:
        task.status = "cancelled" if cancelled else "succeeded"
        task.result_json = None if cancelled else result_json
        task.completed_at = now
        _event(db, task, "task.cancelled" if cancelled else "task.succeeded",
               "Task stopped after cancellation request." if cancelled else "Task completed.",
               {"previous_status": previous_status})
    task.worker_id = None
    task.lease_expires_at = None
    task.heartbeat_at = now
    task.next_attempt_at = None
    db.commit()
    return True


def _safe_error_summary(value: str) -> str:
    # Keep diagnostics useful without persisting common credential formats.
    value = str(value)
    value = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+=*", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)\b(sk-[A-Za-z0-9_-]{12,})\b", "[REDACTED_API_KEY]", value)
    value = re.sub(r"(?i)(api[_-]?key\s*[:=]\s*)[^\s,;]+", r"\1[REDACTED]", value)
    return value[:4000]


def _record_dead_letter(db: Session, task: models.AgentTask, source: str, now: datetime) -> None:
    """Upsert one task receipt in the same transaction as its terminal failure."""
    entry = db.query(models.AgentTaskDeadLetter).filter(
        models.AgentTaskDeadLetter.task_id == task.id
    ).with_for_update().first()
    if entry is None:
        entry = models.AgentTaskDeadLetter(
            id=str(uuid.uuid4()), task_id=task.id,
            workspace_id=task.workspace_id,
            failure_reason=_safe_error_summary(task.error_summary or "Task failed."),
            failure_source=source, attempt_count=task.attempt_count,
            status="open", created_at=now,
        )
        db.add(entry)
    else:
        entry.failure_reason = _safe_error_summary(task.error_summary or "Task failed.")
        entry.failure_source = source
        entry.attempt_count = task.attempt_count
        entry.status = "open"
        entry.created_at = now
        entry.updated_at = now
    _event(db, task, "task.dead_lettered", "Task exhausted its execution attempts and entered the dead-letter queue.", {
        "failure_source": source, "attempt_count": task.attempt_count, "dead_letter_id": entry.id,
    })


def fail_task(
    db: Session,
    task_id: str,
    worker_id: str,
    error_summary: str,
    retry_delay_seconds: int = 10,
) -> bool:
    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.worker_id == worker_id,
        models.AgentTask.status.in_(["running", "cancel_requested"]),
    ).with_for_update().first()
    if task is None:
        return False

    now = utcnow()
    if task.status == "cancel_requested":
        task.status = "cancelled"
        task.completed_at = now
        event_type = "task.cancelled"
        message = "Task cancelled while execution was stopping."
    elif task.attempt_count < task.max_attempts:
        delay = max(1, min(retry_delay_seconds, 3600))
        task.status = "queued"
        task.next_attempt_at = now + timedelta(seconds=delay)
        event_type = "task.retry_scheduled"
        message = "Task failed; retry scheduled."
    else:
        task.status = "failed"
        task.completed_at = now
        event_type = "task.failed"
        message = "Task exhausted its retry attempts."

    task.error_summary = _safe_error_summary(error_summary)
    if task.status == "failed":
        _record_dead_letter(db, task, "attempts_exhausted", now)
    task.worker_id = None
    task.lease_expires_at = None
    task.heartbeat_at = now
    _event(db, task, event_type, message, {
        "attempt": task.attempt_count,
        "max_attempts": task.max_attempts,
        "retry_at": task.next_attempt_at.isoformat() if task.next_attempt_at else None,
    })
    db.commit()
    return True


def recover_expired_leases(db: Session) -> dict[str, int]:
    """Recover tasks whose worker lease expired after a process crash."""
    now = utcnow()
    expired = (
        db.query(models.AgentTask)
        .filter(
            models.AgentTask.status.in_(["running", "cancel_requested"]),
            models.AgentTask.lease_expires_at.is_not(None),
            models.AgentTask.lease_expires_at <= now,
        )
        .with_for_update(skip_locked=True)
        .all()
    )
    recovered = 0
    failed = 0
    cancelled = 0
    for task in expired:
        old_worker = task.worker_id
        if task.status == "cancel_requested":
            task.status = "cancelled"
            task.completed_at = now
            event_type = "task.cancelled"
            cancelled += 1
        elif task.attempt_count >= task.max_attempts:
            task.status = "failed"
            task.completed_at = now
            task.error_summary = "Worker lease expired after the final attempt."
            event_type = "task.failed"
            _record_dead_letter(db, task, "lease_expired", now)
            failed += 1
        else:
            task.status = "queued"
            task.next_attempt_at = now
            task.error_summary = "Worker lease expired; task returned to the queue."
            event_type = "task.lease_expired"
            recovered += 1
        task.worker_id = None
        task.lease_expires_at = None
        task.heartbeat_at = now
        _event(db, task, event_type, "Recovered task after worker lease expiry.", {
            "previous_worker_id": old_worker,
            "attempt": task.attempt_count,
            "status": task.status,
        })
    db.commit()
    return {"recovered": recovered, "failed": failed, "cancelled": cancelled}


TaskExecutor = Callable[[dict[str, Any]], dict[str, Any]]


def run_task_once(
    db: Session,
    worker_id: str,
    executor: TaskExecutor,
    lease_seconds: int = 90,
    require_provider_connection: bool = False,
) -> Optional[str]:
    """Claim and execute one task using an explicitly supplied trusted executor."""
    task = claim_next_task(db, worker_id, lease_seconds, require_provider_connection)
    if task is None:
        return None
    task_id = task.id
    task_input = {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "created_by_user_id": task.created_by_user_id,
        "provider_connection_id": task.provider_connection_id,
        "skill_package_id": task.skill_package_id,
        "model_override": task.model_override,
        "free_only": task.free_only,
        "budget_limit_usd": task.budget_limit_usd,
        "title": task.title,
        "goal": task.goal,
        "context": task.context_json or {},
        "orchestration_enabled": task.orchestration_enabled,
        "memory_enabled": task.memory_enabled,
        "memory_limit": task.memory_limit,
        "memory_query": task.memory_query,
        "memory_categories": task.memory_categories_json or [],
        "max_steps": task.max_steps,
        "worker_id": worker_id,
        "attempt_count": task.attempt_count,
    }
    try:
        output = executor(task_input)
        if not isinstance(output, dict):
            raise TypeError("Task executor must return a JSON object")
        complete_task(db, task_id, worker_id, output)
    except Exception as exc:
        fail_task(db, task_id, worker_id, f"{type(exc).__name__}: {exc}")
    return task_id



def save_step_checkpoint(
    db: Session,
    task_id: str,
    worker_id: str,
    step_key: str,
    step_index: int,
    output_json: dict[str, Any],
) -> models.AgentTaskCheckpoint:
    """Persist a completed step exactly once; only the current task lease owner may write."""
    if not isinstance(output_json, dict):
        raise TypeError("checkpoint output must be a JSON object")
    if not step_key or len(step_key) > 120:
        raise ValueError("step_key must contain 1-120 characters")
    if step_index < 0 or step_index > 100:
        raise ValueError("step_index must be between 0 and 100")
    encoded = json.dumps(output_json, ensure_ascii=False, allow_nan=False, sort_keys=True)
    if len(encoded.encode("utf-8")) > 32768:
        raise ValueError("checkpoint output must be 32 KB or smaller")
    digest = __import__("hashlib").sha256(encoded.encode("utf-8")).hexdigest()

    task = db.query(models.AgentTask).filter(
        models.AgentTask.id == task_id,
        models.AgentTask.worker_id == worker_id,
        models.AgentTask.status == "running",
    ).with_for_update().first()
    if task is None:
        raise PermissionError("active task lease ownership is required")

    existing = db.query(models.AgentTaskCheckpoint).filter_by(
        task_id=task_id, step_key=step_key
    ).with_for_update().first()
    if existing:
        if existing.output_digest != digest or existing.step_index != step_index:
            raise ValueError("completed checkpoint is immutable")
        return existing

    checkpoint = models.AgentTaskCheckpoint(
        task_id=task_id,
        step_key=step_key,
        step_index=step_index,
        status="completed",
        output_json=output_json,
        output_digest=digest,
        created_by_attempt=task.attempt_count,
    )
    db.add(checkpoint)
    _event(db, task, "workflow.step_checkpointed", "Workflow step output persisted.", {
        "step_key": step_key,
        "step_index": step_index,
        "output_bytes": len(encoded.encode("utf-8")),
        "output_digest": digest,
    })
    db.commit()
    db.refresh(checkpoint)
    return checkpoint


def list_step_checkpoints(db: Session, task_id: str) -> list[models.AgentTaskCheckpoint]:
    """Return durable completed steps in execution order for safe resume planning."""
    return db.query(models.AgentTaskCheckpoint).filter(
        models.AgentTaskCheckpoint.task_id == task_id,
        models.AgentTaskCheckpoint.status == "completed",
    ).order_by(
        models.AgentTaskCheckpoint.step_index.asc(),
        models.AgentTaskCheckpoint.id.asc(),
    ).all()
