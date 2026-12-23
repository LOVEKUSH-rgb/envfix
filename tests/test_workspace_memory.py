"""Workspace memory CRUD, ownership, archive, and isolation coverage."""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth_routes
from database import Base, get_db
from main import app


@pytest.fixture()
def client(monkeypatch):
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
        yield test_client
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def register(client, email):
    response = client.post("/auth/register", json={
        "full_name": "Memory Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": "Memory Workspace",
    })
    assert response.status_code == 201, response.text
    account = response.json()
    return account, {"Authorization": f"Bearer {account['access_token']}"}


def test_memory_create_search_update_archive_restore_and_delete(client):
    account, headers = register(client, "memory-owner@example.com")
    workspace_id = account["workspace"]["id"]
    base = f"/api/workspaces/{workspace_id}/memory"

    created = client.post(base, headers=headers, json={
        "title": "Deployment decision",
        "content": "Use managed PostgreSQL for production and keep local SQLite for tests.",
        "category": "decision", "tags": ["Architecture", "Database"],
        "source_type": "meeting", "source_reference": "notes/2026-12-23",
        "confidence": 0.95, "pinned": True,
    })
    assert created.status_code == 201, created.text
    entry = created.json()
    assert entry["tags"] == ["architecture", "database"]
    assert entry["created_by_user_id"] == account["user"]["id"]

    listed = client.get(base + "?q=PostgreSQL&category=decision", headers=headers)
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [entry["id"]]

    updated = client.patch(base + "/" + entry["id"], headers=headers, json={
        "content": "Use managed PostgreSQL with automated backups in production.",
        "confidence": 1.0, "tags": ["database", "production"],
    })
    assert updated.status_code == 200, updated.text
    assert updated.json()["updated_by_user_id"] == account["user"]["id"]
    assert updated.json()["confidence"] == 1.0

    archived = client.post(base + "/" + entry["id"] + "/archive", headers=headers)
    assert archived.status_code == 200
    assert archived.json()["archived_at"] is not None
    assert client.get(base, headers=headers).json() == []
    assert len(client.get(base + "?include_archived=true", headers=headers).json()) == 1

    restored = client.post(base + "/" + entry["id"] + "/restore", headers=headers)
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None

    deleted = client.delete(base + "/" + entry["id"], headers=headers)
    assert deleted.status_code == 204
    assert client.get(base + "/" + entry["id"], headers=headers).status_code == 404


def test_memory_is_workspace_scoped_and_rejects_invalid_payloads(client):
    owner, owner_headers = register(client, "memory-private@example.com")
    outsider, outsider_headers = register(client, "memory-outsider@example.com")
    workspace_id = owner["workspace"]["id"]
    base = f"/api/workspaces/{workspace_id}/memory"
    created = client.post(base, headers=owner_headers, json={
        "title": "Private context", "content": "This belongs to one workspace only.",
        "category": "constraint",
    })
    assert created.status_code == 201, created.text
    memory_id = created.json()["id"]

    assert client.get(base, headers=outsider_headers).status_code == 404
    assert client.get(base + "/" + memory_id, headers=outsider_headers).status_code == 404
    assert client.patch(base + "/" + memory_id, headers=outsider_headers, json={
        "title": "Tampered",
    }).status_code == 404
    invalid = client.post(base, headers=owner_headers, json={
        "title": "Bad category", "content": "This must not be accepted.",
        "category": "secret-system-prompt",
    })
    assert invalid.status_code == 422
    blank = client.post(base, headers=owner_headers, json={
        "title": "  ", "content": "A blank title must be rejected.",
    })
    assert blank.status_code == 422
