"""Polling worker for durable EnvFix model tasks.

Run from envfix-backend with the same DATABASE_URL and
ENVFIX_CREDENTIAL_ENCRYPTION_KEY as the API service:
    python -m execution_worker
"""
import logging
import multiprocessing
import os
import signal
import socket
import threading
import time
import uuid

try:
    import resource
except ImportError:  # Windows has no POSIX rlimits; process timeout still applies.
    resource = None

import models

from database import SessionLocal
from agent_executor import execute_model_task
from execution_runtime import recover_expired_leases, run_task_once
from worker_heartbeat import execute_with_heartbeat
from workflow_scheduler import schedule_workflows_once

logger = logging.getLogger("envfix.execution_worker")
_shutdown = threading.Event()


def _request_shutdown(signum, _frame):
    logger.info("Received shutdown signal %s; stopping after the current task boundary", signum)
    _shutdown.set()


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))



def _agent_child_limits(cpu_seconds: int, memory_mb: int) -> None:
    """Apply per-agent OS limits where POSIX rlimits are available."""
    if resource is None:
        return
    memory_bytes = memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
    if hasattr(resource, "RLIMIT_AS"):
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))


def _agent_child_entry(task_input: dict, send_conn, cpu_seconds: int, memory_mb: int) -> None:
    """Spawn target: create a fresh DB session and execute one agent task."""
    db = None
    try:
        _agent_child_limits(cpu_seconds, memory_mb)
        db = SessionLocal()
        result = execute_model_task(task_input, db)
        if not isinstance(result, dict):
            raise TypeError("Agent executor must return a JSON object")
        send_conn.send(("ok", result))
    except BaseException as exc:
        try:
            send_conn.send(("error", type(exc).__name__, str(exc)[:1000]))
        except Exception:
            pass
    finally:
        if db is not None:
            db.close()
        send_conn.close()


def _terminate_child(process) -> None:
    """Stop a task child promptly, escalating if graceful termination stalls."""
    if process.is_alive():
        process.terminate()
        process.join(timeout=3)
    if process.is_alive():
        process.kill()
        process.join(timeout=3)


def _task_still_owned(task_id: str, worker_id: str) -> bool:
    """Return false on cancellation, completion, or lease reassignment."""
    db = SessionLocal()
    try:
        row = db.query(models.AgentTask.status, models.AgentTask.worker_id).filter(
            models.AgentTask.id == task_id
        ).first()
        return bool(row and row[0] == "running" and row[1] == worker_id)
    finally:
        db.close()


def execute_agent_in_child_process(task_input: dict) -> dict:
    """Run agent orchestration in a killable process outside the API/worker parent."""
    task_id = task_input["id"]
    worker_id = task_input["worker_id"]
    timeout_seconds = _bounded_int("ENVFIX_AGENT_TASK_TIMEOUT_SECONDS", 300, 10, 1800)
    cpu_seconds = _bounded_int("ENVFIX_AGENT_CHILD_CPU_SECONDS", 240, 5, 1800)
    memory_mb = _bounded_int("ENVFIX_AGENT_CHILD_MEMORY_MB", 1024, 256, 8192)

    context = multiprocessing.get_context("spawn")
    receive_conn, send_conn = context.Pipe(duplex=False)
    process = context.Process(
        target=_agent_child_entry,
        args=(task_input, send_conn, cpu_seconds, memory_mb),
        name=f"envfix-agent-{task_id[:8]}",
        daemon=True,
    )
    started_at = time.monotonic()
    process.start()
    send_conn.close()
    last_state_check = 0.0
    try:
        while True:
            if receive_conn.poll(0.25):
                try:
                    message = receive_conn.recv()
                except EOFError:
                    message = None
                process.join(timeout=3)
                if message and message[0] == "ok":
                    return message[1]
                if message and message[0] == "error":
                    raise RuntimeError(f"Agent child {message[1]}: {message[2]}")
                raise RuntimeError("Agent child exited without returning a result")

            if not process.is_alive():
                process.join(timeout=1)
                if receive_conn.poll():
                    continue
                raise RuntimeError(f"Agent child exited unexpectedly (exit code {process.exitcode})")

            elapsed = time.monotonic() - started_at
            if elapsed >= timeout_seconds:
                _terminate_child(process)
                raise TimeoutError(f"Agent task exceeded its {timeout_seconds}-second execution limit")

            if elapsed - last_state_check >= 0.5:
                last_state_check = elapsed
                if not _task_still_owned(task_id, worker_id):
                    _terminate_child(process)
                    raise RuntimeError("Agent child stopped because cancellation or lease loss was detected")
    finally:
        receive_conn.close()
        if process.is_alive():
            _terminate_child(process)
        process.close()


def run_forever() -> None:
    worker_id = os.getenv(
        "ENVFIX_WORKER_ID",
        f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}",
    )[:128]
    poll_seconds = _bounded_int("ENVFIX_WORKER_POLL_SECONDS", 2, 1, 30)
    lease_seconds = _bounded_int("ENVFIX_WORKER_LEASE_SECONDS", 90, 10, 3600)
    signal.signal(signal.SIGTERM, _request_shutdown)
    signal.signal(signal.SIGINT, _request_shutdown)
    logger.info("EnvFix task worker started: %s", worker_id)

    while not _shutdown.is_set():
        db = SessionLocal()
        try:
            scheduled = schedule_workflows_once(db)
            if scheduled:
                logger.info("Queued %s scheduled workflow run(s)", scheduled)
            recovery = recover_expired_leases(db)
            if any(recovery.values()):
                logger.info("Recovered expired tasks: %s", recovery)

            task_id = run_task_once(
                db,
                worker_id,
                lambda task: execute_with_heartbeat(
                    task,
                    worker_id,
                    lease_seconds,
                    SessionLocal,
                    lambda task_data: execute_agent_in_child_process(task_data),
                ),
                lease_seconds=lease_seconds,
                require_provider_connection=True,
            )
            if task_id:
                logger.info("Processed task %s", task_id)
            else:
                _shutdown.wait(poll_seconds)
        except KeyboardInterrupt:
            logger.info("EnvFix task worker stopping")
            break
        except Exception:
            # Avoid logging exception payloads that might contain provider or user data.
            logger.error("Worker iteration failed; will retry after a short delay")
            _shutdown.wait(poll_seconds)
        finally:
            db.close()

    logger.info("EnvFix task worker stopped cleanly")


def main() -> None:
    logging.basicConfig(
        level=os.getenv("ENVFIX_WORKER_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run_forever()


if __name__ == "__main__":
    main()
