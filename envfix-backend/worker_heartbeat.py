"""Lease heartbeat helper for long-running worker executor calls."""
import logging
import threading
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from execution_runtime import heartbeat_task

logger = logging.getLogger("envfix.execution_worker")


class WorkerHeartbeat:
    """Keep a task lease alive using a separate DB session/thread."""

    def __init__(
        self,
        task_id: str,
        worker_id: str,
        lease_seconds: int,
        session_factory: sessionmaker,
        interval_seconds: int | None = None,
    ):
        self.task_id = task_id
        self.worker_id = worker_id
        self.lease_seconds = lease_seconds
        self.session_factory = session_factory
        self.interval_seconds = interval_seconds or max(3, lease_seconds // 3)
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = threading.Thread(
            target=self._run,
            name=f"envfix-heartbeat-{task_id[:8]}",
            daemon=True,
        )

    @property
    def lease_lost(self) -> bool:
        return self._lost.is_set()

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=max(1, self.interval_seconds + 1))

    def _run(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            db: Session = self.session_factory()
            try:
                owned = heartbeat_task(
                    db,
                    self.task_id,
                    self.worker_id,
                    lease_seconds=self.lease_seconds,
                )
                if not owned:
                    self._lost.set()
                    logger.warning("Worker lost lease for task %s", self.task_id)
                    return
            except Exception:
                # A transient DB error is not proof of lease loss. Retry next interval;
                # lease recovery remains the final crash-safety mechanism.
                logger.warning("Could not refresh lease for task %s", self.task_id)
            finally:
                db.close()


def execute_with_heartbeat(
    task_input: dict,
    worker_id: str,
    lease_seconds: int,
    session_factory: sessionmaker,
    executor: Callable[[dict], dict],
    heartbeat_interval_seconds: int | float | None = None,
) -> dict:
    heartbeat = WorkerHeartbeat(
        task_id=task_input["id"],
        worker_id=worker_id,
        lease_seconds=lease_seconds,
        session_factory=session_factory,
        interval_seconds=heartbeat_interval_seconds,
    )
    heartbeat.start()
    try:
        result = executor(task_input)
    finally:
        heartbeat.stop()
    if heartbeat.lease_lost:
        raise RuntimeError("Worker lost task lease while executor was running")
    return result
