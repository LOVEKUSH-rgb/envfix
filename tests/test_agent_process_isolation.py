"""Safety tests for killable, resource-bounded agent child processes."""
import sys
from pathlib import Path
from types import SimpleNamespace

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import execution_worker


def test_agent_child_limits_apply_cpu_and_address_space(monkeypatch):
    calls = []
    fake_resource = SimpleNamespace(
        RLIMIT_CPU=1,
        RLIMIT_AS=2,
        setrlimit=lambda kind, limits: calls.append((kind, limits)),
    )
    monkeypatch.setattr(execution_worker, "resource", fake_resource)
    execution_worker._agent_child_limits(120, 768)
    assert calls == [
        (1, (120, 121)),
        (2, (768 * 1024 * 1024, 768 * 1024 * 1024)),
    ]


def test_agent_child_limits_are_portable_when_posix_resource_is_unavailable(monkeypatch):
    monkeypatch.setattr(execution_worker, "resource", None)
    execution_worker._agent_child_limits(120, 768)


def test_child_entry_uses_its_own_session_and_returns_result(monkeypatch):
    class FakeSession:
        closed = False
        def close(self):
            self.closed = True

    class FakePipe:
        message = None
        def send(self, value):
            self.message = value
        def close(self):
            pass

    session = FakeSession()
    monkeypatch.setattr(execution_worker, "_agent_child_limits", lambda *args: None)
    monkeypatch.setattr(execution_worker, "SessionLocal", lambda: session)
    monkeypatch.setattr(execution_worker, "execute_model_task", lambda task, db: {"content": "ok"})
    pipe = FakePipe()
    execution_worker._agent_child_entry({"id": "task"}, pipe, 60, 512)
    assert pipe.message == ("ok", {"content": "ok"})
    assert session.closed is True


def test_child_termination_escalates_when_terminate_does_not_stop_process():
    class FakeProcess:
        alive = True
        terminated = False
        killed = False
        def is_alive(self):
            return self.alive
        def terminate(self):
            self.terminated = True
        def kill(self):
            self.killed = True
            self.alive = False
        def join(self, timeout=None):
            pass

    process = FakeProcess()
    execution_worker._terminate_child(process)
    assert process.terminated is True
    assert process.killed is True
    assert process.alive is False


def test_agent_worker_configuration_is_bounded(monkeypatch):
    monkeypatch.setenv("ENVFIX_AGENT_TASK_TIMEOUT_SECONDS", "999999")
    assert execution_worker._bounded_int("ENVFIX_AGENT_TASK_TIMEOUT_SECONDS", 300, 10, 1800) == 1800
    monkeypatch.setenv("ENVFIX_AGENT_CHILD_MEMORY_MB", "not-an-int")
    assert execution_worker._bounded_int("ENVFIX_AGENT_CHILD_MEMORY_MB", 1024, 256, 8192) == 1024
