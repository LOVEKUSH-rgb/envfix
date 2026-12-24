"""Tests for the workspace-scoped tool permission and approval control plane."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

import auth_routes  # noqa: E402
import models  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
    auth_routes._login_failure_buckets.clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        test_client.testing_session = testing_session
        yield test_client
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client, email, workspace_name):
    response = client.post("/auth/register", json={
        "full_name": "Tool Gateway Tester",
        "email": email,
        "password": "a-strong-test-password-123",
        "workspace_name": workspace_name,
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def test_catalog_is_authenticated_workspace_scoped_and_marks_grants(client):
    owner, headers = register(client, "tool-owner@example.com", "Tool Workspace")
    workspace_id = owner["workspace"]["id"]

    catalog = client.get(f"/api/workspaces/{workspace_id}/tools/catalog", headers=headers)
    assert catalog.status_code == 200
    entries = {item["name"]: item for item in catalog.json()}
    assert entries["workspace.tasks.list"]["risk"] == "read"
    assert entries["workspace.files.write"]["approval_required"] is True
    assert entries["workspace.files.write"]["execution_available"] is False
    assert entries["workspace.files.write"]["granted_to_current_user"] is False

    assert client.get(f"/api/workspaces/{workspace_id}/tools/catalog").status_code == 401


def test_admin_grant_request_review_and_audit_trail(client):
    owner, owner_headers = register(client, "tool-admin@example.com", "Approval Workspace")
    workspace_id = owner["workspace"]["id"]
    requester, requester_headers = register(client, "tool-requester@example.com", "Other Workspace")

    # Add the requester as a member of the owner's workspace for this isolated test.
    db = client.testing_session()
    db.add(models.OrganizationMembership(
        user_id=requester["user"]["id"], org_id=workspace_id, role="member"
    ))
    db.commit()
    db.close()

    grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants",
        headers=owner_headers,
        json={"user_id": requester["user"]["id"], "tool_name": "workspace.files.write", "enabled": True},
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["is_enabled"] is True

    request = client.post(
        f"/api/workspaces/{workspace_id}/tools/approvals",
        headers=requester_headers,
        json={
            "tool_name": "workspace.files.write",
            "arguments": {"project_id": "demo", "path": "README.md", "content": "Hello"},
            "reason": "Update the project README with the agreed overview.",
        },
    )
    assert request.status_code == 201, request.text
    approval_id = request.json()["id"]
    assert request.json()["status"] == "pending"

    # Requesters cannot approve their own side-effecting actions.
    self_approval = client.post(
        f"/api/workspaces/{workspace_id}/tools/approvals/{approval_id}/approve",
        headers=requester_headers,
    )
    assert self_approval.status_code == 403

    approved = client.post(
        f"/api/workspaces/{workspace_id}/tools/approvals/{approval_id}/approve",
        headers=owner_headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["reviewed_by_user_id"] == owner["user"]["id"]

    audit = client.get(f"/api/workspaces/{workspace_id}/tools/audit", headers=owner_headers)
    assert audit.status_code == 200
    event_types = {item["event_type"] for item in audit.json()}
    assert {"tool.grant_enabled", "tool.approval_requested", "tool.approval_approved"} <= event_types


def test_approval_requires_grant_and_rejects_secret_fields(client):
    owner, headers = register(client, "tool-safety@example.com", "Safety Workspace")
    workspace_id = owner["workspace"]["id"]

    no_grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/approvals",
        headers=headers,
        json={
            "tool_name": "browser.navigate",
            "arguments": {"url": "https://example.com"},
            "reason": "Open the documentation page for review.",
        },
    )
    assert no_grant.status_code == 403

    client.post(
        f"/api/workspaces/{workspace_id}/tools/grants",
        headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "browser.navigate", "enabled": True},
    )
    secret = client.post(
        f"/api/workspaces/{workspace_id}/tools/approvals",
        headers=headers,
        json={
            "tool_name": "browser.navigate",
            "arguments": {"url": "https://example.com", "api_key": "do-not-store"},
            "reason": "Open the documentation page for review.",
        },
    )
    assert secret.status_code == 422

    for sensitive_key in (
        "privateKey", "accessToken", "refreshToken", "clientSecret",
        "x-api-key", "GITHUB_TOKEN", "AWS_SECRET_ACCESS_KEY",
    ):
        rejected = client.post(
            f"/api/workspaces/{workspace_id}/tools/approvals",
            headers=headers,
            json={
                "tool_name": "browser.navigate",
                "arguments": {"url": "https://example.com", sensitive_key: "opaque-secret-value-123456"},
                "reason": "Open the documentation page for review.",
            },
        )
        assert rejected.status_code == 422, sensitive_key


def test_member_cannot_manage_grants_or_read_workspace_audit(client):
    owner, owner_headers = register(client, "tool-owner2@example.com", "Role Workspace")
    member, member_headers = register(client, "tool-member2@example.com", "Member Workspace")
    workspace_id = owner["workspace"]["id"]
    db = client.testing_session()
    db.add(models.OrganizationMembership(
        user_id=member["user"]["id"], org_id=workspace_id, role="member"
    ))
    db.commit()
    db.close()

    denied = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants",
        headers=member_headers,
        json={"user_id": member["user"]["id"], "tool_name": "workspace.tasks.list", "enabled": True},
    )
    assert denied.status_code == 403
    assert client.get(f"/api/workspaces/{workspace_id}/tools/audit", headers=member_headers).status_code == 403
    assert client.get(f"/api/workspaces/{workspace_id}/tools/grants", headers=owner_headers).status_code == 200


def test_granted_read_only_tools_execute_and_write_tools_stay_blocked(client):
    owner, headers = register(client, "tool-runner@example.com", "Runner Workspace")
    workspace_id = owner["workspace"]["id"]

    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json={"title": "Read-only tool test", "goal": "Verify the workspace task reader works safely."},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    no_grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.list", "arguments": {"limit": 10}},
    )
    assert no_grant.status_code == 403

    grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants",
        headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.tasks.list", "enabled": True},
    )
    assert grant.status_code == 200
    grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants",
        headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.tasks.read", "enabled": True},
    )
    assert grant.status_code == 200

    listed = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.list", "arguments": {"limit": 10}},
    )
    assert listed.status_code == 200, listed.text
    assert any(item["id"] == task_id for item in listed.json()["result"])

    read = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.read", "arguments": {"task_id": task_id}},
    )
    assert read.status_code == 200, read.text
    assert read.json()["result"]["title"] == "Read-only tool test"

    invalid = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.list", "arguments": {"limit": 1000}},
    )
    assert invalid.status_code == 422

    blocked = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.files.write", "arguments": {"path": "README.md"}},
    )
    assert blocked.status_code == 409

    audit = client.get(f"/api/workspaces/{workspace_id}/tools/audit", headers=headers)
    assert audit.status_code == 200
    assert any(item["event_type"] == "tool.invoked" for item in audit.json())



def test_gateway_reads_bounded_task_events_and_skill_markdown(client):
    owner, headers = register(client, "tool-reader@example.com", "Read Workspace")
    workspace_id = owner["workspace"]["id"]
    task = client.post(
        f"/api/workspaces/{workspace_id}/tasks",
        headers=headers,
        json={"title": "Event reader task", "goal": "Verify task event reading is workspace scoped."},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    db = client.testing_session()
    db.add(models.AgentTaskEvent(
        task_id=task_id, actor_user_id=owner["user"]["id"],
        event_type="task.note", message="A safe event.", payload={"source": "test"},
    ))
    skill = models.SkillPackage(
        id="gateway-read-skill", workspace_id=workspace_id,
        created_by_user_id=owner["user"]["id"], slug="gateway-guide",
        name="Gateway Guide", description="A harmless guide.", version="1.0.0",
        source_filename="guide.zip", source_type="upload", sha256_digest="b" * 64,
        manifest_json={}, files_json={
            "SKILL.md": "# Gateway Guide\\nUse verified sources.",
            "scripts/run.py": "print('must never be exposed')",
        },
        risk_flags_json=[], review_status="approved", enabled=True,
    )
    db.add(skill)
    db.commit()
    skill_id = skill.id
    db.close()

    for tool_name in ("workspace.tasks.events", "workspace.skills.read"):
        granted = client.post(
            f"/api/workspaces/{workspace_id}/tools/grants",
            headers=headers,
            json={"user_id": owner["user"]["id"], "tool_name": tool_name, "enabled": True},
        )
        assert granted.status_code == 200, granted.text

    events = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.events", "arguments": {"task_id": task_id, "limit": 10}},
    )
    assert events.status_code == 200, events.text
    assert "task.note" in [item["event_type"] for item in events.json()["result"]]

    skill_read = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.skills.read", "arguments": {"skill_id": skill_id}},
    )
    assert skill_read.status_code == 200, skill_read.text
    assert skill_read.json()["result"]["skill_markdown"].startswith("# Gateway Guide")
    assert "scripts/run.py" not in skill_read.text

    invalid_cursor = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke",
        headers=headers,
        json={"tool_name": "workspace.tasks.events", "arguments": {"task_id": task_id, "after_id": -1}},
    )
    assert invalid_cursor.status_code == 422


def test_grants_support_project_skill_scope_expiry_and_daily_limits(client):
    owner, headers = register(client, "tool-scope-admin@example.com", "Scoped Workspace")
    workspace_id = owner["workspace"]["id"]
    db = client.testing_session()
    project = models.WorkspaceProject(
        id="gateway-scoped-project", workspace_id=workspace_id,
        created_by_user_id=owner["user"]["id"], name="Scoped Project", description="",
    )
    skill = models.SkillPackage(
        id="gateway-scoped-skill", workspace_id=workspace_id,
        created_by_user_id=owner["user"]["id"], slug="scoped-skill",
        name="Scoped Skill", description="Read-only guide.", version="1.0.0",
        source_filename="scoped.zip", source_type="upload", sha256_digest="f"*64,
        manifest_json={}, files_json={"SKILL.md":"# Scoped skill"},
        risk_flags_json=[], enabled=True, review_status="approved",
    )
    db.add_all([project, skill]); db.commit()
    project_id, skill_id = project.id, skill.id
    db.close()

    project_grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants", headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.projects.files.read",
              "enabled": True, "project_id": project_id, "expires_in_hours": 24,
              "max_invocations_per_day": 25},
    )
    assert project_grant.status_code == 200, project_grant.text
    assert project_grant.json()["project_id"] == project_id
    assert project_grant.json()["max_invocations_per_day"] == 25
    assert project_grant.json()["expires_at"] is not None

    invalid_scope = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants", headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.tasks.list",
              "enabled": True, "project_id": project_id},
    )
    assert invalid_scope.status_code == 422

    skill_grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants", headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.skills.read",
              "enabled": True, "skill_package_id": skill_id},
    )
    assert skill_grant.status_code == 200, skill_grant.text
    allowed = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke", headers=headers,
        json={"tool_name": "workspace.skills.read", "arguments": {"skill_id": skill_id}},
    )
    assert allowed.status_code == 200, allowed.text
    denied = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke", headers=headers,
        json={"tool_name": "workspace.skills.read", "arguments": {"skill_id": "another-skill"}},
    )
    assert denied.status_code == 403


def test_tool_grant_daily_invocation_limit_returns_429(client):
    owner, headers = register(client, "tool-limit-admin@example.com", "Limited Workspace")
    workspace_id = owner["workspace"]["id"]
    grant = client.post(
        f"/api/workspaces/{workspace_id}/tools/grants", headers=headers,
        json={"user_id": owner["user"]["id"], "tool_name": "workspace.tasks.list",
              "enabled": True, "max_invocations_per_day": 1},
    )
    assert grant.status_code == 200, grant.text
    first = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke", headers=headers,
        json={"tool_name": "workspace.tasks.list", "arguments": {"limit": 5}},
    )
    assert first.status_code == 200, first.text
    second = client.post(
        f"/api/workspaces/{workspace_id}/tools/invoke", headers=headers,
        json={"tool_name": "workspace.tasks.list", "arguments": {"limit": 5}},
    )
    assert second.status_code == 429
