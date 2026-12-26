"""Tests for persistent workspace chat and tenant/user isolation."""
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import auth_routes  # noqa: E402
from database import Base, get_db  # noqa: E402
from main import app  # noqa: E402


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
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


def register(client, email, workspace_name):
    response = client.post("/auth/register", json={
        "full_name": "Chat Tester", "email": email,
        "password": "a-strong-test-password-123", "workspace_name": workspace_name,
    })
    assert response.status_code == 201, response.text
    data = response.json()
    return data["workspace"]["id"], {"Authorization": "Bearer " + data["access_token"]}


def create_connection(client, workspace_id, headers):
    response = client.post(f"/api/workspaces/{workspace_id}/providers", headers=headers, json={
        "provider": "openai", "label": "Test OpenAI", "default_model": "test-model",
        "api_key": "sk-fake-model-key-123456789", "input_cost_per_million_usd": 2.0,
        "output_cost_per_million_usd": 8.0,
    })
    assert response.status_code == 201, response.text
    return response.json()


def create_conversation(client, workspace_id, headers):
    connection = create_connection(client, workspace_id, headers)
    response = client.post(f"/api/workspaces/{workspace_id}/chat/conversations", headers=headers, json={
        "model_source": "cloud", "connection_id": connection["id"], "model": "test-model",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_workspace_chat_persists_messages_and_generates_title(client):
    workspace_id, headers = register(client, "chat-owner@example.com", "Chat Space")
    conversation = create_conversation(client, workspace_id, headers)
    conversation_id = conversation["id"]
    user_message = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}/messages",
        headers=headers, json={"role": "user", "content": "Help me design the API"},
    )
    assert user_message.status_code == 201
    assistant_message = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}/messages",
        headers=headers, json={"role": "assistant", "content": "Start with resource boundaries.", "provider": "openai",
                               "usage": {"total_tokens": 18, "estimated_cost_usd": 0.001, "ignored": "secret"}},
    )
    assert assistant_message.status_code == 201
    detail = client.get(f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}", headers=headers)
    assert detail.status_code == 200
    data = detail.json()
    assert data["title"] == "Help me design the API"
    assert [item["role"] for item in data["messages"]] == ["user", "assistant"]
    assert [item["sequence"] for item in data["messages"]] == [1, 2]
    assert data["messages"][1]["usage"] == {"total_tokens": 18, "estimated_cost_usd": 0.001}


def test_chat_conversation_is_private_to_creator_and_workspace(client):
    workspace_id, owner_headers = register(client, "chat-private-owner@example.com", "Private Space")
    _, outsider_headers = register(client, "chat-private-outsider@example.com", "Other Space")
    conversation = create_conversation(client, workspace_id, owner_headers)
    conversation_id = conversation["id"]
    assert client.get(f"/api/workspaces/{workspace_id}/chat/conversations/{conversation_id}", headers=outsider_headers).status_code == 404
    assert client.get(f"/api/workspaces/{workspace_id}/chat/conversations", headers=outsider_headers).status_code == 404


def test_chat_rejects_mismatched_model_source(client):
    workspace_id, headers = register(client, "chat-invalid@example.com", "Invalid Space")
    response = client.post(f"/api/workspaces/{workspace_id}/chat/conversations", headers=headers, json={
        "model_source": "local", "connection_id": "11111111-1111-4111-8111-111111111111",
        "model": "llama3",
    })
    assert response.status_code == 422


def test_chat_message_rejects_blank_content(client):
    workspace_id, headers = register(client, "chat-blank@example.com", "Blank Space")
    conversation = create_conversation(client, workspace_id, headers)
    response = client.post(
        f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}/messages",
        headers=headers, json={"role": "user", "content": "   "},
    )
    assert response.status_code == 422


def test_conversation_can_be_renamed_and_other_users_cannot_rename_it(client):
    workspace_id, owner_headers = register(client, "chat-rename-owner@example.com", "Rename Space")
    _, outsider_headers = register(client, "chat-rename-outsider@example.com", "Other Space")
    conversation = create_conversation(client, workspace_id, owner_headers)
    url = f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}"
    renamed = client.patch(url, headers=owner_headers, json={"title": "  API design notes  "})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "API design notes"
    assert client.patch(url, headers=owner_headers, json={"title": "  "}).status_code == 422
    assert client.patch(url, headers=outsider_headers, json={"title": "Private title"}).status_code == 404


def test_chat_attachment_upload_preview_delete_and_creator_isolation(client):
    workspace_id, owner_headers = register(client, "chat-attachment-owner@example.com", "Attachment Space")
    _, outsider_headers = register(client, "chat-attachment-outsider@example.com", "Other Space")
    conversation = create_conversation(client, workspace_id, owner_headers)
    base = f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}/attachments"
    uploaded = client.post(base, headers=owner_headers, files={
        "file": ("design-notes.txt", b"First line\nSecond line", "text/plain")
    })
    assert uploaded.status_code == 201, uploaded.text
    item = uploaded.json()
    assert item["mime_type"] == "text/plain"
    assert item["extraction_status"] == "ready"
    assert item["preview"] == "First line\nSecond line"
    assert len(item["sha256"]) == 64
    assert client.get(base, headers=outsider_headers).status_code == 404
    assert client.delete(base + "/" + item["id"], headers=outsider_headers).status_code == 404
    assert client.delete(base + "/" + item["id"], headers=owner_headers).status_code == 204
    assert client.get(base, headers=owner_headers).json()["items"] == []


def test_chat_attachment_rejects_mismatched_pdf_signature(client):
    workspace_id, headers = register(client, "chat-attachment-pdf@example.com", "PDF Space")
    conversation = create_conversation(client, workspace_id, headers)
    url = f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}/attachments"
    response = client.post(url, headers=headers, files={
        "file": ("fake.pdf", b"this is not a PDF", "application/pdf")
    })
    assert response.status_code == 415


def test_chat_attachment_rejects_html_and_executable_disguised_as_text(client):
    workspace_id, headers = register(client, "chat-attachment-sniff@example.com", "Sniff Space")
    conversation = create_conversation(client, workspace_id, headers)
    url = f"/api/workspaces/{workspace_id}/chat/conversations/{conversation['id']}/attachments"
    html = client.post(url, headers=headers, files={
        "file": ("page.txt", b"<!doctype html><html><body>no</body></html>", "text/plain")
    })
    executable = client.post(url, headers=headers, files={
        "file": ("program.txt", b"MZ\\x90\\x00binary", "text/plain")
    })
    elf = client.post(url, headers=headers, files={
        "file": ("program-elf.txt", bytes((0x7f,)) + b"ELF payload", "text/plain")
    })
    assert html.status_code == 415
    assert executable.status_code == 415
    assert elf.status_code == 415


def test_chat_attachment_extracts_csv_with_row_and_column_boundaries():
    import chat_routes

    mime, extracted, status = chat_routes._extract_attachment("table.csv", b"name,value\nalpha,1\nbeta,2")
    assert mime == "text/csv"
    assert status == "ready"
    assert extracted == "name | value\nalpha | 1\nbeta | 2"


def test_chat_attachment_extracts_docx_and_rejects_external_relationships():
    import io
    import zipfile
    import chat_routes

    document = b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Project brief</w:t></w:r></w:p></w:body></w:document>'
    content_types = b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>'
    valid = io.BytesIO()
    with zipfile.ZipFile(valid, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", document)
    mime, extracted, status = chat_routes._extract_attachment("brief.docx", valid.getvalue())
    assert mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert extracted == "Project brief"
    assert status == "ready"

    unsafe = io.BytesIO()
    relationships = b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="https://example.com/evil" TargetMode="External"/></Relationships>'
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", relationships)
    with pytest.raises(Exception) as error:
        chat_routes._extract_attachment("unsafe.docx", unsafe.getvalue())
    assert getattr(error.value, "status_code", None) == 415
