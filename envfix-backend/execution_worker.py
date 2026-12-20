"""Polling worker for durable EnvFix model tasks.

Run from envfix-backend with the same DATABASE_URL and
ENVFIX_CREDENTIAL_ENCRYPTION_KEY as the API service:
    python -m execution_worker
"""
import logging
import os
import socket
import time
import uuid

from database import SessionLocal
from agent_executor import execute_model_task
from execution_runtime import recover_expired_leases, run_task_once

logger = logging.getLogger("envfix.execution_worker")


def _bounded_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def run_forever() -> None:
    worker_id = os.getenv(
        "ENVFIX_WORKER_ID",
        f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:8]}",
    )[:128]
    poll_seconds = _bounded_int("ENVFIX_WORKER_POLL_SECONDS", 2, 1, 30)
    lease_seconds = _bounded_int("ENVFIX_WORKER_LEASE_SECONDS", 90, 10, 3600)
    logger.info("EnvFix task worker started: %s", worker_id)

    while True:
        db = SessionLocal()
        try:
            recovery = recover_expired_leases(db)
            if any(recovery.values()):
                logger.info("Recovered expired tasks: %s", recovery)

            task_id = run_task_once(
                db,
                worker_id,
                lambda task: execute_model_task(task, db),
                lease_seconds=lease_seconds,
                require_provider_connection=True,
            )
            if task_id:
                logger.info("Processed task %s", task_id)
            else:
                time.sleep(poll_seconds)
        except KeyboardInterrupt:
            logger.info("EnvFix task worker stopping")
            break
        except Exception:
            # Avoid logging exception payloads that might contain provider or user data.
            logger.error("Worker iteration failed; will retry after a short delay")
            time.sleep(poll_seconds)
        finally:
            db.close()


def main() -> None:
    logging.basicConfig(
        level=os.getenv("ENVFIX_WORKER_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    run_forever()


if __name__ == "__main__":
    main()
