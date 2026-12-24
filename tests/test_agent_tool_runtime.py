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
        id=f"grant-{workspace.id}-{name}", workspace_id=workspace.id, user_id=user.id,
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



def test_agent_can_read_task_events_with_cursor_and_workspace_scope(tool_db):
    db, user, workspace, other_workspace, task = tool_db
    grant(db, user, workspace, "workspace.tasks.events")
    first = models.AgentTaskEvent(
        task_id=task.id, actor_user_id=user.id, event_type="task.created",
        message="Task created.", payload={"source": "test"},
    )
    second = models.AgentTaskEvent(
        task_id=task.id, actor_user_id=user.id, event_type="task.started",
        message="Task started.", payload={},
    )
    db.add_all([first, second])
    db.commit()
    events = invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.events", {
        "task_id": task.id, "after_id": first.id, "limit": 10,
    })
    assert [item["id"] for item in events] == [second.id]
    grant(db, user, other_workspace, "workspace.tasks.events")
    with pytest.raises(ValueError, match="Task not found"):
        invoke_agent_read_tool(db, other_workspace.id, user.id, "workspace.tasks.events", {
            "task_id": task.id,
        })


def test_agent_can_read_bounded_skill_markdown_only(tool_db):
    db, user, workspace, _, _ = tool_db
    skill = models.SkillPackage(
        id="agent-read-skill", workspace_id=workspace.id, created_by_user_id=user.id,
        slug="safe-guide", name="Safe Guide", description="A harmless guide.", version="1.0.0",
        source_filename="safe-guide.zip", source_type="upload", sha256_digest="a" * 64,
        manifest_json={}, files_json={
            "SKILL.md": "# Safe Guide\\nUse verified sources.",
            "references/methodology.md": "# Methodology\\nPrefer primary sources.",
            "references/data.json": '{"schema": 1}',
            "extra.py": "print('never run')",
        },
        risk_flags_json=[], enabled=True, review_status="approved",
    )
    db.add(skill)
    db.commit()
    grant(db, user, workspace, "workspace.skills.read")
    result = invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {
        "skill_id": skill.id,
    })
    assert result["skill_markdown"].startswith("# Safe Guide")
    assert result["available_reference_files"] == ["references/data.json", "references/methodology.md"]
    assert "extra.py" not in result["available_reference_files"]
    assert "untrusted" in result["trust_note"]
    reference = invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {
        "skill_id": skill.id, "path": "references/methodology.md",
    })
    assert reference["content"].startswith("# Methodology")
    assert reference["path"] == "references/methodology.md"
    assert "untrusted" in reference["trust_note"]
    with pytest.raises(ValueError, match="available text reference"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {
            "skill_id": skill.id, "path": "extra.py",
        })
    with pytest.raises(ValueError, match="safe relative"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {
            "skill_id": skill.id, "path": "../outside.md",
        })


def test_agent_project_tools_are_scoped_and_stage_without_applying(tool_db):
    db,user,workspace,_,_=tool_db
    project=models.WorkspaceProject(id="agent-project-1",workspace_id=workspace.id,created_by_user_id=user.id,name="Agent Project",description="")
    db.add(project)
    db.add(models.WorkspaceProjectFile(id="agent-project-file-1",project_id=project.id,path="README.md",content="# Original\\n",sha256_digest="a"*64,version=1,updated_by_user_id=user.id))
    db.commit()
    for name in ("workspace.projects.files.list","workspace.projects.files.search","workspace.projects.files.read","workspace.projects.changes.stage"): grant(db,user,workspace,name)
    task=models.AgentTask(id="agent-project-task-1",workspace_id=workspace.id,created_by_user_id=user.id,title="Update project readme",goal="Improve the README")
    db.add(task);db.commit()
    context={"project_id":project.id,"task_id":task.id}
    assert invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.files.list",{},context)[0]["path"]=="README.md"
    assert invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.files.search",{"query":"Original"},context)[0]["line_number"]==1
    assert invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.files.read",{"path":"README.md"},context)["content"]=="# Original\\n"
    staged=invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.changes.stage",{"title":"Improve project readme","reason":"Clarify the project setup instructions.","changes":[{"path":"README.md","content":"# Updated\\n","expected_version":1}]},context)
    assert staged["status"]=="pending"
    assert db.query(models.WorkspaceProjectFile).filter_by(project_id=project.id).one().content=="# Original\\n"
    request=db.query(models.WorkspaceChangeRequest).filter_by(id=staged["change_request_id"]).one()
    assert request.status=="pending" and request.task_id==task.id
    events=db.query(models.AgentTaskEvent).filter_by(task_id=task.id).all()
    assert len(events)==1 and events[0].event_type=="project.change_requested"
    assert events[0].payload["change_request_id"]==request.id


def test_agent_project_tools_require_project_and_reject_unsafe_paths(tool_db):
    db,user,workspace,_,_=tool_db
    grant(db,user,workspace,"workspace.projects.files.read")
    with pytest.raises(ValueError,match="no project selected"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.files.read",{"path":"README.md"},{})
    project=models.WorkspaceProject(id="agent-project-safe",workspace_id=workspace.id,created_by_user_id=user.id,name="Safe Project",description="")
    db.add(project);db.commit()
    with pytest.raises(ValueError,match="Unsafe project file path"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.projects.files.read",{"path":"../outside"},{"project_id":project.id})



def test_agent_cannot_read_disabled_skill_resources(tool_db):
    db, user, workspace, _, _ = tool_db
    skill = models.SkillPackage(
        id="agent-read-disabled-skill", workspace_id=workspace.id, created_by_user_id=user.id,
        slug="disabled-guide", name="Disabled Guide", description="A disabled guide.", version="1.0.0",
        source_filename="disabled.zip", source_type="upload", sha256_digest="b" * 64,
        manifest_json={}, files_json={"SKILL.md": "# Disabled", "references/guide.md": "private guidance"},
        risk_flags_json=[], enabled=False, review_status="disabled",
    )
    db.add(skill)
    db.commit()
    grant(db, user, workspace, "workspace.skills.read")
    with pytest.raises(ValueError, match="Enabled skill not found"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {
            "skill_id": skill.id, "path": "references/guide.md",
        })


def test_skill_bound_agent_tool_requires_both_skill_approval_and_workspace_grant(tool_db):
    db, user, workspace, _, _ = tool_db
    skill = models.SkillPackage(id="skill-capability-gated", workspace_id=workspace.id, created_by_user_id=user.id, slug="capability-guide", name="Capability Guide", description="Scoped access.", version="1.0.0", source_filename="skill.zip", source_type="upload", sha256_digest="c"*64, manifest_json={"capabilities":["workspace.tasks.list"]}, files_json={"SKILL.md":"# Guide"}, risk_flags_json=[], enabled=True, approved_capabilities_json=[])
    db.add(skill); db.commit(); grant(db,user,workspace,"workspace.tasks.list")
    context={"skill_package_id":skill.id}
    with pytest.raises(PermissionError,match="not been approved"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.tasks.list",{"limit":5},context)
    skill.approved_capabilities_json=["workspace.tasks.list"]; db.commit()
    assert isinstance(invoke_agent_read_tool(db,workspace.id,user.id,"workspace.tasks.list",{"limit":5},context),list)
    db.query(models.WorkspaceToolGrant).filter_by(workspace_id=workspace.id,user_id=user.id,tool_name="workspace.tasks.list").one().is_enabled=False;db.commit()
    with pytest.raises(PermissionError,match="has not enabled this tool"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.tasks.list",{"limit":5},context)


def test_agent_can_execute_only_selected_approved_wasm_skill_with_workspace_grant(tool_db, monkeypatch):
    import base64
    import skill_wasm_runtime
    db, user, workspace, _, _ = tool_db
    skill = models.SkillPackage(
        id="agent-wasm-skill", workspace_id=workspace.id, created_by_user_id=user.id,
        slug="wasm-transform", name="Wasm Transform", description="Bounded transform.",
        version="1.0.0", source_filename="wasm-transform.skill", source_type="upload",
        sha256_digest="d" * 64,
        manifest_json={"capabilities": ["workspace.skills.execute"],
                       "runtime": {"type": "wasm", "entrypoint": "module.wasm"}},
        files_json={"SKILL.md": "# Transform", "module.wasm": "wasm-base64:" + base64.b64encode(b"module-bytes").decode()},
        risk_flags_json=[], enabled=True, approved_capabilities_json=["workspace.skills.execute"],
    )
    db.add(skill); db.commit()
    grant(db, user, workspace, "workspace.skills.execute")
    monkeypatch.setattr(skill_wasm_runtime, "execute_wasm_module", lambda module, value: {"answer": value["n"] + 1})
    context={"skill_package_id": skill.id, "task_id": "agent-tool-task-1"}
    result=invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.execute", {"input":{"n":4}}, context)
    assert result == {"skill_id": skill.id, "version":"1.0.0", "runtime":"wasm", "result":{"answer":5}}
    audit=db.query(models.ToolAuditEvent).filter_by(event_type="agent.skill_execution_succeeded").one()
    assert audit.metadata_json == {"skill_id":skill.id,"runtime":"wasm","output_keys":["answer"]}
    with pytest.raises(ValueError, match="credential or secret fields"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.execute", {"input":{"api_key":"must-not-pass"}}, context)
    with pytest.raises(ValueError, match="requires one JSON object"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.execute", {"input":{"n":4},"skill_id":"other"}, context)


def test_agent_wasm_skill_requires_all_three_approval_gates(tool_db):
    import base64
    db,user,workspace,_,_=tool_db
    skill=models.SkillPackage(
        id="agent-wasm-gates",workspace_id=workspace.id,created_by_user_id=user.id,
        slug="wasm-gates",name="Wasm Gates",description="Gated module.",version="1.0.0",
        source_filename="gates.skill",source_type="upload",sha256_digest="e"*64,
        manifest_json={"capabilities":["workspace.skills.execute"],"runtime":{"type":"wasm","entrypoint":"module.wasm"}},
        files_json={"module.wasm":"wasm-base64:"+base64.b64encode(b"module-bytes").decode()},
        risk_flags_json=[],enabled=True,approved_capabilities_json=[],
    )
    db.add(skill);db.commit()
    grant(db,user,workspace,"workspace.skills.execute")
    context={"skill_package_id":skill.id}
    with pytest.raises(PermissionError,match="not been approved"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.skills.execute",{"input":{}},context)
    skill.approved_capabilities_json=["workspace.skills.execute"];db.commit()
    db.query(models.WorkspaceToolGrant).filter_by(workspace_id=workspace.id,user_id=user.id,tool_name="workspace.skills.execute").one().is_enabled=False;db.commit()
    with pytest.raises(PermissionError,match="has not enabled this tool"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.skills.execute",{"input":{}},context)
    db.query(models.WorkspaceToolGrant).filter_by(workspace_id=workspace.id,user_id=user.id,tool_name="workspace.skills.execute").one().is_enabled=True;db.commit()
    skill.enabled=False;db.commit()
    with pytest.raises(PermissionError,match="unavailable"):
        invoke_agent_read_tool(db,workspace.id,user.id,"workspace.skills.execute",{"input":{}},context)


def test_scoped_project_grant_blocks_other_projects(tool_db):
    db, user, workspace, _, _ = tool_db
    first = models.WorkspaceProject(id="scoped-project-one", workspace_id=workspace.id, created_by_user_id=user.id, name="One", description="")
    second = models.WorkspaceProject(id="scoped-project-two", workspace_id=workspace.id, created_by_user_id=user.id, name="Two", description="")
    db.add_all([first, second])
    db.add(models.WorkspaceProjectFile(id="scoped-file-one", project_id=first.id, path="README.md", content="one", sha256_digest="a" * 64, version=1))
    db.add(models.WorkspaceProjectFile(id="scoped-file-two", project_id=second.id, path="README.md", content="two", sha256_digest="b" * 64, version=1))
    db.commit()
    db.add(models.WorkspaceToolGrant(
        id="scoped-project-grant", workspace_id=workspace.id, user_id=user.id,
        tool_name="workspace.projects.files.read", granted_by_user_id=user.id,
        is_enabled=True, project_id=first.id,
    ))
    db.commit()
    assert invoke_agent_read_tool(db, workspace.id, user.id, "workspace.projects.files.read", {"path": "README.md"}, {"project_id": first.id})["content"] == "one"
    with pytest.raises(PermissionError, match="restricted to a different project"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.projects.files.read", {"path": "README.md"}, {"project_id": second.id})


def test_expired_and_rate_limited_tool_grants_are_enforced(tool_db):
    from datetime import datetime, timedelta, timezone
    from tool_authorization import ToolRateLimitExceeded
    db, user, workspace, _, _ = tool_db
    expired = models.WorkspaceToolGrant(
        id="expired-tool-grant", workspace_id=workspace.id, user_id=user.id,
        tool_name="workspace.tasks.list", granted_by_user_id=user.id, is_enabled=True,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db.add(expired); db.commit()
    with pytest.raises(PermissionError, match="expired"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 5})
    expired.is_enabled = True
    expired.expires_at = None
    expired.max_invocations_per_day = 1
    db.commit()
    assert invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 5})
    with pytest.raises(ToolRateLimitExceeded, match="24-hour invocation limit"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.tasks.list", {"limit": 5})


def test_skill_scoped_grant_only_allows_selected_skill(tool_db):
    db, user, workspace, _, _ = tool_db
    skill_a = models.SkillPackage(
        id="scope-skill-a", workspace_id=workspace.id, created_by_user_id=user.id,
        slug="scope-a", name="Scope A", description="A", version="1.0.0",
        source_filename="a.zip", source_type="upload", sha256_digest="a"*64,
        manifest_json={}, files_json={"SKILL.md":"# A"}, risk_flags_json=[], enabled=True,
    )
    skill_b = models.SkillPackage(
        id="scope-skill-b", workspace_id=workspace.id, created_by_user_id=user.id,
        slug="scope-b", name="Scope B", description="B", version="1.0.0",
        source_filename="b.zip", source_type="upload", sha256_digest="b"*64,
        manifest_json={}, files_json={"SKILL.md":"# B"}, risk_flags_json=[], enabled=True,
    )
    db.add_all([skill_a, skill_b])
    db.add(models.WorkspaceToolGrant(
        id="scoped-skill-grant", workspace_id=workspace.id, user_id=user.id,
        tool_name="workspace.skills.read", granted_by_user_id=user.id,
        is_enabled=True, skill_package_id=skill_a.id,
    ))
    db.commit()
    assert invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {"skill_id": skill_a.id})["id"] == skill_a.id
    with pytest.raises(PermissionError, match="restricted to a different skill"):
        invoke_agent_read_tool(db, workspace.id, user.id, "workspace.skills.read", {"skill_id": skill_b.id})
