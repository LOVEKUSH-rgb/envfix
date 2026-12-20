"""Tests for permission-scoped read-only tools used by the queued AI agent."""
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

import models
from database import Base
from agent_tool_runtime import invoke_agent_read_tool


@pytest.fixture()
def tool_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = factory()
    user = models.User(email="agent-tools@example.com", full_name="Agent Tool User", password_hash="test")
    workspace = models.Organization(name="Agent Tool Workspace", admin_api_key="test-key")
    other_workspace = models.Organization(name="Other Workspace", admin_api_key="other-key")
    db.add_all([user, workspace, other_workspace])
    db.flush()
    task = models.AgentTask(
        id="agent-tool-task-1", workspace_id=workspace.id, created_by_user_id=user.id,
        title="Test task", goal="Read this task safely in its workspace",
        status="queued", context_json={}, max_steps=3, max_attempts=1, attempt_count=0,
    )
    db.add(task)
    db.commit()
    yield db, user, workspace, other_workspace, task
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def grant(db, user, workspace, name):
    db.add(models.WorkspaceToolGrant(
        id="grant-" + name, workspace_id=workspace.id, user_id=user.id,
        tool_name=name, granted_by_user_id=user.id, is_enabled=True,
    ))
    db.commit()


def test_agent_tool_requires_task_owner_grant(tool_db):
    db, user, workspace, _, _ = tool_db
    with pytest.raises(PermissionError):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 5})


def test_agent_tool_reads_only_the_requested_workspace_and_audits(tool_db):
    db, user, workspace, other_workspace, task = tool_db
    grant(db, user, workspace, "workspace.tasks.list")
    grant(db, user, workspace, "workspace.tasks.read")

    listed = invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 10})
    assert [item["id"] for item in listed] == [task.id]
    assert all(item["id"] != other_workspace.id for item in listed)

    read = invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.read", {"task_id": task.id})
    assert read["title"] == "Test task"
    assert db.query(models.ToolAuditEvent).filter_by(
        workspace_id=workspace.id, actor_user_id=user.id, event_type="agent.tool_invoked"
    ).count() == 2


def test_agent_tool_rejects_unknown_tools_and_unbounded_arguments(tool_db):
    db, user, workspace, _, _ = tool_db
    with pytest.raises(ValueError):
        invoke_agent_read_tool(db, workspace.id, user.id, "browser.navigate", {"url": "https://example.com"})
    grant(db, user, workspace, "workspace.tasks.list")
    with pytest.raises(ValueError):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 5000})
