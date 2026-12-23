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
