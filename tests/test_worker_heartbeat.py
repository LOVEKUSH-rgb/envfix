"""Tests for worker heartbeat behavior during long-running model calls."""
import sys
import threading
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest
import worker_heartbeat


class FakeSession:
    def close(self):
        pass


def test_execute_with_heartbeat_refreshes_lease_while_executor_runs(monkeypatch):
    calls = []
    monkeypatch.setattr(
        worker_heartbeat,
        "heartbeat_task",
        lambda db, task_id, worker_id, lease_seconds: calls.append(task_id) or True,
    )

    result = worker_heartbeat.execute_with_heartbeat(
        {"id": "task-long-call"},
        "worker-a",
        30,
        FakeSession,
        lambda task: (time.sleep(0.055) or {"ok": True}),
        heartbeat_interval_seconds=0.01,
    )

    assert result == {"ok": True}
    assert calls
    assert set(calls) == {"task-long-call"}


def test_execute_with_heartbeat_rejects_lost_lease(monkeypatch):
    monkeypatch.setattr(
        worker_heartbeat,
        "heartbeat_task",
        lambda *args, **kwargs: False,
    )

    with pytest.raises(RuntimeError, match="lost task lease"):
        worker_heartbeat.execute_with_heartbeat(
            {"id": "task-lost"},
            "worker-a",
            30,
            FakeSession,
            lambda task: (time.sleep(0.04) or {"ok": True}),
            heartbeat_interval_seconds=0.01,
        )
