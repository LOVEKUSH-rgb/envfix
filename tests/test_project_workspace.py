"""Tests for database-backed, approval-gated project workspace files."""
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
from agent_tool_runtime import invoke_agent_read_tool  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client():
    auth_routes._login_failure_buckets.clear()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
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
        "full_name": "Project Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": workspace_name,
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def add_member(client, workspace_id, member):
    db = client.testing_session()
    db.add(models.OrganizationMembership(
        user_id=member["user"]["id"], org_id=workspace_id, role="member"
    ))
    db.commit()
    db.close()


def create_project(client, workspace_id, headers):
    response = client.post(
        f"/api/workspaces/{workspace_id}/projects",
        headers=headers,
        json={"name": "Demo App", "description": "An approved project workspace."},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def stage(client, workspace_id, project_id, headers, path="README.md", content="# Demo\n",
          expected_version=0):
    return client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests",
        headers=headers,
        json={
            "title": "Create project documentation",
            "reason": "Add the initial project documentation for review.",
            "changes": [{"path": path, "content": content, "expected_version": expected_version}],
        },
    )


def test_project_change_requires_different_admin_approval_and_creates_revision(client):
    owner, owner_headers = register(client, "project-owner@example.com", "Project Workspace")
    member, member_headers = register(client, "project-member@example.com", "Member Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, owner_headers)

    request = stage(client, workspace_id, project_id, member_headers)
    assert request.status_code == 201, request.text
    request_id = request.json()["id"]
    assert request.json()["status"] == "pending"

    # A staged change is not visible as a project file before approval.
    files = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files", headers=owner_headers
    )
    assert files.status_code == 200 and files.json() == []

    self_approval = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}/approve",
        headers=member_headers,
    )
    assert self_approval.status_code == 403

    approved = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}/approve",
        headers=owner_headers,
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "applied"

    read = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/README.md",
        headers=owner_headers,
    )
    assert read.status_code == 200
    assert read.json()["content"] == "# Demo\n"
    assert read.json()["version"] == 1

    history = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/revisions?path=README.md",
        headers=owner_headers,
    )
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["version"] == 1


def test_project_file_search_is_workspace_scoped_and_bounded(client):
    owner, headers = register(client, "project-search@example.com", "Search Workspace")
    member, member_headers = register(client, "project-search-member@example.com", "Member Workspace")
    _, outsider_headers = register(client, "project-search-outsider@example.com", "Other Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, headers)
    staged = stage(client, workspace_id, project_id, member_headers, content="alpha\nbeta important setting\nomega\n")
    assert staged.status_code == 201, staged.text
    approved = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{staged.json()['id']}/approve",
        headers=headers,
    )
    assert approved.status_code == 200
    found = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/search?q=important",
        headers=headers,
    )
    assert found.status_code == 200
    assert found.json()["results"][0]["path"] == "README.md"
    assert found.json()["results"][0]["line_number"] == 2
    assert "important" in found.json()["results"][0]["snippet"]
    too_short = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/search?q=x",
        headers=headers,
    )
    assert too_short.status_code == 422
    forbidden = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/search?q=important",
        headers=outsider_headers,
    )
    assert forbidden.status_code == 404


def test_change_request_detail_returns_safe_unified_diff_to_requester_and_admin(client):
    owner, owner_headers = register(client, "project-diff-owner@example.com", "Diff Workspace")
    member, member_headers = register(client, "project-diff-member@example.com", "Member Workspace")
    outsider, outsider_headers = register(client, "project-diff-outsider@example.com", "Outside Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, owner_headers)

    initial = stage(client, workspace_id, project_id, member_headers, content="old line\\nkeep\\n")
    assert initial.status_code == 201, initial.text
    approved = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{initial.json()['id']}/approve",
        headers=owner_headers,
    )
    assert approved.status_code == 200
    proposed = stage(client, workspace_id, project_id, member_headers,
                     content="new line\\nkeep\\n", expected_version=1)
    assert proposed.status_code == 201, proposed.text
    request_id = proposed.json()["id"]

    detail = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}",
        headers=owner_headers,
    )
    assert detail.status_code == 200, detail.text
    file = detail.json()["files"][0]
    assert file["before"] == "old line\\nkeep\\n"
    assert file["after"] == "new line\\nkeep\\n"
    assert "-old line" in file["diff"] and "+new line" in file["diff"]
    assert file["current_version"] == 1

    requester_detail = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}",
        headers=member_headers,
    )
    assert requester_detail.status_code == 200
    hidden_from_outsider = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}",
        headers=outsider_headers,
    )
    assert hidden_from_outsider.status_code == 404


def test_task_linked_project_change_records_apply_and_reject_events(client):
    owner, owner_headers = register(client, "project-lifecycle-owner@example.com", "Lifecycle Workspace")
    member, member_headers = register(client, "project-lifecycle-member@example.com", "Member Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, owner_headers)
    db = client.testing_session()
    task = models.AgentTask(id="linked-project-task", workspace_id=workspace_id, created_by_user_id=member["user"]["id"], title="Update application", goal="Stage safe project edits")
    db.add(task); db.commit()
    task_id = task.id
    db.close()
    for content, decision, expected in [("first\\n", "reject", "rejected"), ("second\\n", "approve", "applied")]:
        staged = stage(client, workspace_id, project_id, member_headers, content=content)
        assert staged.status_code == 201, staged.text
        db = client.testing_session()
        request = db.query(models.WorkspaceChangeRequest).filter_by(id=staged.json()["id"]).one()
        request.task_id = task_id
        db.commit(); db.close()
        response = client.post(f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{staged.json()['id']}/{decision}", headers=owner_headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == expected
    db = client.testing_session()
    events = db.query(models.AgentTaskEvent).filter_by(task_id=task.id).order_by(models.AgentTaskEvent.id).all()
    assert [event.event_type for event in events] == ["project.change_rejected", "project.change_applied"]
    db.close()


def test_change_request_uses_optimistic_version_and_blocks_unsafe_paths(client):
    owner, headers = register(client, "project-validation@example.com", "Validation Workspace")
    workspace_id = owner["workspace"]["id"]
    project_id = create_project(client, workspace_id, headers)

    traversal = stage(client, workspace_id, project_id, headers, path="../outside.txt")
    assert traversal.status_code == 422

    secret_file = stage(client, workspace_id, project_id, headers, path=".env")
    assert secret_file.status_code == 422

    stale = stage(client, workspace_id, project_id, headers, expected_version=1)
    assert stale.status_code == 409


def test_approved_file_can_be_rolled_back_only_through_new_approval(client):
    owner, owner_headers = register(client, "rollback-owner@example.com", "Rollback Workspace")
    member, member_headers = register(client, "rollback-member@example.com", "Member Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, owner_headers)

    first = stage(client, workspace_id, project_id, member_headers, content="version one\n")
    assert first.status_code == 201, first.text
    first_approved = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{first.json()['id']}/approve",
        headers=owner_headers,
    )
    assert first_approved.status_code == 200

    second = stage(client, workspace_id, project_id, member_headers, content="version two\n", expected_version=1)
    assert second.status_code == 201, second.text
    second_approved = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{second.json()['id']}/approve",
        headers=owner_headers,
    )
    assert second_approved.status_code == 200

    history = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/revisions?path=README.md",
        headers=owner_headers,
    ).json()
    version_one = next(item for item in history if item["version"] == 1)

    rollback = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/rollback",
        headers=member_headers,
        json={"revision_id": version_one["id"], "reason": "Restore the previous stable project version."},
    )
    assert rollback.status_code == 201, rollback.text
    assert rollback.json()["status"] == "pending"

    before_approval = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/README.md",
        headers=owner_headers,
    )
    assert before_approval.json()["content"] == "version two\n"

    applied = client.post(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{rollback.json()['id']}/approve",
        headers=owner_headers,
    )
    assert applied.status_code == 200, applied.text
    after = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/README.md",
        headers=owner_headers,
    )
    assert after.json()["content"] == "version one\n"
    assert after.json()["version"] == 3


def test_workspace_membership_is_required_for_project_access(client):
    owner, owner_headers = register(client, "project-private@example.com", "Private Workspace")
    outsider, outsider_headers = register(client, "project-outsider@example.com", "Other Workspace")
    workspace_id = owner["workspace"]["id"]
    project_id = create_project(client, workspace_id, owner_headers)
    response = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}",
        headers=outsider_headers,
    )
    assert response.status_code == 404

 
def test_agent_staged_change_is_reviewable_and_applied_from_task_timeline_flow(client):
    owner, owner_headers = register(client, "agent-review-owner@example.com", "Agent Review Workspace")
    member, member_headers = register(client, "agent-review-member@example.com", "Member Workspace")
    workspace_id = owner["workspace"]["id"]
    add_member(client, workspace_id, member)
    project_id = create_project(client, workspace_id, owner_headers)

    db = client.testing_session()
    task = models.AgentTask(
        id="agent-review-task", workspace_id=workspace_id,
        created_by_user_id=member["user"]["id"], title="Improve README",
        goal="Propose a clear project setup guide.",
    )
    db.add(task)
    db.add(models.WorkspaceToolGrant(
        id="agent-review-stage-grant", workspace_id=workspace_id,
        user_id=member["user"]["id"], tool_name="workspace.projects.changes.stage",
        granted_by_user_id=owner["user"]["id"], is_enabled=True, project_id=project_id,
    ))
    db.commit()

    staged = invoke_agent_read_tool(
        db, workspace_id, member["user"]["id"], "workspace.projects.changes.stage",
        {
            "title": "Improve project setup guide",
            "reason": "Add concise setup steps for developers joining the project.",
            "changes": [{
                "path": "README.md",
                "content": "# Demo App\\n\\nInstall dependencies and run the application.\\n",
                "expected_version": 0,
            }],
        },
        {"project_id": project_id, "task_id": task.id},
    )
    assert staged["status"] == "pending"
    request_id = staged["change_request_id"]
    assert db.query(models.WorkspaceProjectFile).filter_by(project_id=project_id).count() == 0
    event = db.query(models.AgentTaskEvent).filter_by(task_id=task.id).one()
    assert event.event_type == "project.change_requested"
    assert event.payload["change_request_id"] == request_id
    db.close()

    base = f"/api/workspaces/{workspace_id}/projects/{project_id}/change-requests/{request_id}"
    detail = client.get(base, headers=owner_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["request"]["status"] == "pending"
    assert "+Install dependencies" in detail.json()["files"][0]["diff"]

    applied = client.post(base + "/approve", headers=owner_headers)
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "applied"
    file = client.get(
        f"/api/workspaces/{workspace_id}/projects/{project_id}/files/README.md",
        headers=owner_headers,
    )
    assert file.status_code == 200
    assert file.json()["content"].startswith("# Demo App")
    db = client.testing_session()
    event_types = [
        row.event_type for row in db.query(models.AgentTaskEvent)
        .filter_by(task_id=task.id).order_by(models.AgentTaskEvent.id).all()
    ]
    assert event_types == ["project.change_requested", "project.change_applied"]
    db.close()
