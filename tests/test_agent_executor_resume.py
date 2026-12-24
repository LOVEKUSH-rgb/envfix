"""Regression tests for reuse of completed agent execution checkpoints."""
import asyncio
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import agent_executor
import models
from database import Base


def test_completed_agent_result_is_reused_without_another_provider_call(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    user = models.User(
        email="resume-agent@example.com",
        full_name="Resume Agent",
        password_hash="not-a-real-password-hash",
    )
    workspace = models.Organization(name="Resume Workspace", admin_api_key="resume-test-key")
    db.add_all([user, workspace])
    db.flush()

    connection = models.ProviderConnection(
        id="resume-provider-0001",
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        provider="openai",
        label="Test provider",
        default_model="test-model",
        encrypted_api_key="test-encrypted-secret",
        key_hint="test",
        is_enabled=True,
    )
    task = models.AgentTask(
        id="resume-agent-task-0001",
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        provider_connection_id=connection.id,
        title="Resume safely",
        goal="Return a short result",
        status="running",
        worker_id="resume-worker",
        attempt_count=1,
        max_attempts=3,
        context_json={},
    )
    db.add_all([connection, task])
    db.commit()

    calls = {"count": 0}

    async def fake_provider(*args, **kwargs):
        calls["count"] += 1
        return ('{"action":"final","content":"completed once"}', 12, 5)

    monkeypatch.setattr(agent_executor, "_call_provider", fake_provider)
    monkeypatch.setattr(agent_executor, "decrypt_provider_secret", lambda value: "fake-secret")

    task_input = {
        "id": task.id,
        "worker_id": "resume-worker",
        "workspace_id": workspace.id,
        "created_by_user_id": user.id,
        "provider_connection_id": connection.id,
        "title": task.title,
        "goal": task.goal,
        "context": {},
        "max_steps": 2,
    }

    first = agent_executor.execute_model_task(task_input, db)
    second = agent_executor.execute_model_task(task_input, db)

    assert first["content"] == "completed once"
    assert second == first
    assert calls["count"] == 1

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_agent_tool_result_is_reused_after_worker_retry_without_reinvoking_tool(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(autocommit=False, autoflush=False, bind=engine)()

    user = models.User(
        email="resume-tool@example.com",
        full_name="Resume Tool",
        password_hash="not-a-real-password-hash",
    )
    workspace = models.Organization(name="Resume Tool Workspace", admin_api_key="resume-tool-key")
    db.add_all([user, workspace])
    db.flush()
    connection = models.ProviderConnection(
        id="resume-tool-provider",
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        provider="openai",
        label="Test provider",
        default_model="test-model",
        encrypted_api_key="test-encrypted-secret",
        key_hint="test",
        is_enabled=True,
    )
    task = models.AgentTask(
        id="resume-tool-task",
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        provider_connection_id=connection.id,
        title="Use a tool and recover",
        goal="Read workspace data and summarize it",
        status="running",
        worker_id="worker-one",
        attempt_count=1,
        max_attempts=3,
        context_json={},
    )
    db.add_all([connection, task])
    db.commit()

    provider_calls = {"count": 0}
    tool_calls = {"count": 0}

    async def fake_provider(*args, **kwargs):
        provider_calls["count"] += 1
        if provider_calls["count"] == 1:
            return ('{"action":"tool_call","tool_name":"workspace.tasks.list","arguments":{"limit":5}}', 10, 3)
        if provider_calls["count"] == 2:
            raise RuntimeError("simulated worker interruption after tool checkpoint")
        return ('{"action":"final","content":"recovered without repeating the tool"}', 8, 2)

    def fake_tool(*args, **kwargs):
        tool_calls["count"] += 1
        return [{"id": "task-1", "title": "Existing task", "status": "succeeded"}]

    monkeypatch.setattr(agent_executor, "_call_provider", fake_provider)
    monkeypatch.setattr(agent_executor, "decrypt_provider_secret", lambda value: "fake-secret")
    monkeypatch.setattr(agent_executor, "invoke_agent_read_tool", fake_tool)

    task_input = {
        "id": task.id,
        "worker_id": "worker-one",
        "workspace_id": workspace.id,
        "created_by_user_id": user.id,
        "provider_connection_id": connection.id,
        "title": task.title,
        "goal": task.goal,
        "context": {},
        "max_steps": 2,
    }

    import pytest
    with pytest.raises(RuntimeError, match="simulated worker interruption"):
        agent_executor.execute_model_task(task_input, db)

    assert tool_calls["count"] == 1
    assert db.query(models.AgentTaskCheckpoint).filter_by(
        task_id=task.id, step_key="agent.tool_result.0"
    ).count() == 1

    task.worker_id = "worker-two"
    task.attempt_count = 2
    db.commit()
    task_input["worker_id"] = "worker-two"

    result = agent_executor.execute_model_task(task_input, db)

    assert result["content"] == "recovered without repeating the tool"
    assert tool_calls["count"] == 1
    assert provider_calls["count"] == 3
    assert result["tool_calls"] == [{"tool_name": "workspace.tasks.list", "status": "succeeded"}]

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
