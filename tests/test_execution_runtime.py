"""Tests for worker leases, retries and task recovery."""
from datetime import timedelta
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import models
from database import Base
from execution_runtime import (
    claim_next_task,
    complete_task,
    fail_task,
    heartbeat_task,
    recover_expired_leases,
    run_task_once,
    _safe_error_summary,
    utcnow,
)


@pytest.fixture()
def runtime_task():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSession()
    user = models.User(
        email="runtime@example.com",
        full_name="Runtime Test",
        password_hash="not-a-real-password-hash",
    )
    org = models.Organization(name="Runtime Workspace", admin_api_key="runtime-test-key")
    db.add_all([user, org])
    db.flush()
    task = models.AgentTask(
        id="runtime-task-0001",
        workspace_id=org.id,
        created_by_user_id=user.id,
        title="Run a task",
        goal="Run a test task using a test executor",
        status="queued",
        context_json={},
        max_steps=5,
        max_attempts=2,
        attempt_count=0,
    )
    db.add(task)
    db.commit()
    yield db, task.id
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_claim_heartbeat_and_complete(runtime_task):
    db, task_id = runtime_task
    task = claim_next_task(db, "worker-a", lease_seconds=30)
    assert task.id == task_id
    assert task.status == "running"
    assert task.worker_id == "worker-a"
    assert task.attempt_count == 1

    assert heartbeat_task(db, task_id, "worker-a", lease_seconds=45) is True
    assert complete_task(db, task_id, "worker-a", {"verified": True}) is True

    refreshed = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert refreshed.status == "succeeded"
    assert refreshed.result_json == {"verified": True}
    assert refreshed.worker_id is None
    assert [event.event_type for event in refreshed.events] == [
        "task.claimed", "task.succeeded"
    ]


def test_worker_ownership_is_required(runtime_task):
    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    assert heartbeat_task(db, task_id, "worker-b") is False
    assert complete_task(db, task_id, "worker-b", {"ok": True}) is False


def test_failed_task_retries_then_becomes_terminal(runtime_task):
    db, task_id = runtime_task
    first = claim_next_task(db, "worker-a")
    assert first.attempt_count == 1
    assert fail_task(db, task_id, "worker-a", "temporary error", retry_delay_seconds=1)

    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert task.status == "queued"
    task.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()

    second = claim_next_task(db, "worker-b")
    assert second.attempt_count == 2
    assert fail_task(db, task_id, "worker-b", "permanent error")

    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert task.status == "failed"
    assert task.completed_at is not None
    assert task.error_summary == "permanent error"


def test_expired_worker_lease_recovers_task(runtime_task):
    db, task_id = runtime_task
    claim_next_task(db, "worker-crashed")
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    task.lease_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    counts = recover_expired_leases(db)
    db.refresh(task)
    assert counts == {"recovered": 1, "failed": 0, "cancelled": 0}
    assert task.status == "queued"
    assert task.worker_id is None
    assert any(event.event_type == "task.lease_expired" for event in task.events)


def test_expired_lease_after_final_attempt_fails_task_and_dead_letters(runtime_task):
    db, task_id = runtime_task
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    task.attempt_count = task.max_attempts
    task.status = "running"
    task.worker_id = "lost-worker"
    task.lease_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    counts = recover_expired_leases(db)
    db.refresh(task)
    assert counts == {"recovered": 0, "failed": 1, "cancelled": 0}
    assert task.status == "failed"
    entry = db.query(models.AgentTaskDeadLetter).filter_by(task_id=task_id).one()
    assert entry.failure_source == "lease_expired"
    assert entry.attempt_count == task.max_attempts
    assert entry.status == "open"


def test_only_terminal_attempt_failures_enter_dead_letter_queue(runtime_task):
    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    assert fail_task(db, task_id, "worker-a", "temporary failure", retry_delay_seconds=1)
    assert db.query(models.AgentTaskDeadLetter).filter_by(task_id=task_id).count() == 0
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    task.next_attempt_at = utcnow() - timedelta(seconds=1)
    db.commit()
    claim_next_task(db, "worker-b")
    assert fail_task(db, task_id, "worker-b", "final failure")
    entry = db.query(models.AgentTaskDeadLetter).filter_by(task_id=task_id).one()
    assert entry.failure_reason == "final failure"
    assert entry.failure_source == "attempts_exhausted"
    assert entry.attempt_count == 2
    assert entry.status == "open"
    assert [event.event_type for event in task.events].count("task.dead_lettered") == 1



def test_error_summary_redacts_common_api_credentials():
    message = "Request failed: Bearer abc.def.ghi api_key=secret-value sk-abcdefghijklmnop"
    safe = _safe_error_summary(message)
    assert "abc.def.ghi" not in safe
    assert "secret-value" not in safe
    assert "sk-abcdefghijklmnop" not in safe


def test_complete_task_rejects_oversized_result(runtime_task):
    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    with pytest.raises(ValueError):
        complete_task(db, task_id, "worker-a", {"large": "x" * 70000})



def test_worker_can_skip_tasks_without_provider_configuration(runtime_task):
    db, task_id = runtime_task
    claimed = claim_next_task(
        db,
        "model-worker",
        require_provider_connection=True,
    )
    assert claimed is None
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert task.status == "queued"



def test_step_checkpoint_persists_and_is_returned_in_order(runtime_task):
    from execution_runtime import save_step_checkpoint, list_step_checkpoints

    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    second = save_step_checkpoint(db, task_id, "worker-a", "implement", 1, {"files": ["a.py"]})
    first = save_step_checkpoint(db, task_id, "worker-a", "plan", 0, {"steps": ["plan", "implement"]})
    assert second.output_json == {"files": ["a.py"]}
    assert [item.step_key for item in list_step_checkpoints(db, task_id)] == ["plan", "implement"]


def test_checkpoint_is_idempotent_but_immutable(runtime_task):
    from execution_runtime import save_step_checkpoint

    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    first = save_step_checkpoint(db, task_id, "worker-a", "plan", 0, {"summary": "safe"})
    repeated = save_step_checkpoint(db, task_id, "worker-a", "plan", 0, {"summary": "safe"})
    assert first.id == repeated.id
    with pytest.raises(ValueError, match="immutable"):
        save_step_checkpoint(db, task_id, "worker-a", "plan", 0, {"summary": "changed"})


def test_checkpoint_requires_current_worker_and_enforces_size(runtime_task):
    from execution_runtime import save_step_checkpoint

    db, task_id = runtime_task
    claim_next_task(db, "worker-a")
    with pytest.raises(PermissionError):
        save_step_checkpoint(db, task_id, "worker-b", "plan", 0, {"ok": True})
    with pytest.raises(ValueError, match="32 KB"):
        save_step_checkpoint(db, task_id, "worker-a", "plan", 0, {"large": "x" * 33000})



def test_executor_receives_lease_identity_for_checkpoint_writes(runtime_task):
    db, task_id = runtime_task
    captured = {}

    def executor(task_input):
        captured.update(task_input)
        return {"verified": True}

    assert run_task_once(db, "resume-worker", executor) == task_id
    assert captured["worker_id"] == "resume-worker"
    assert captured["attempt_count"] == 1
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert task.status == "succeeded"


def test_complete_task_pauses_for_approval_and_releases_worker(runtime_task):
    db, task_id = runtime_task
    claim_next_task(db, "approval-worker")
    assert complete_task(db, task_id, "approval-worker", {
        "__task_status": "waiting_approval", "approval_id": "approval-123"
    })
    task = db.query(models.AgentTask).filter_by(id=task_id).one()
    assert task.status == "waiting_approval"
    assert task.completed_at is None
    assert task.result_json is None
    assert task.worker_id is None
    assert task.lease_expires_at is None
    assert [event.event_type for event in task.events][-1] == "task.waiting_approval"
    assert claim_next_task(db, "another-worker") is None
