"""Security and durability tests for reusable workflow webhook triggers."""
import sys, time, json, hashlib, hmac
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from cryptography.fernet import Fernet
BACKEND_DIR=Path(__file__).resolve().parents[1]/"envfix-backend"
if str(BACKEND_DIR) not in sys.path: sys.path.insert(0,str(BACKEND_DIR))
import auth_routes
from database import Base,get_db
from main import app

@pytest.fixture()
def webhook_client(monkeypatch):
    auth_routes._login_failure_buckets.clear()
    monkeypatch.setenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY",Fernet.generate_key().decode("ascii"))
    engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
    factory=sessionmaker(autocommit=False,autoflush=False,bind=engine)
    Base.metadata.create_all(bind=engine)
    def override():
        db=factory()
        try: yield db
        finally: db.close()
    app.dependency_overrides[get_db]=override
    with TestClient(app) as client: yield client,factory
    app.dependency_overrides.clear()
    auth_routes._login_failure_buckets.clear()
    Base.metadata.drop_all(bind=engine);engine.dispose()

def register(c,email):
    r=c.post("/auth/register",json={"full_name":"Webhook Tester","email":email,"password":"a-strong-test-password-123","workspace_name":"Webhook Workspace"})
    assert r.status_code==201,r.text
    a=r.json();return a,{"Authorization":f"Bearer {a['access_token']}"}

def setup_workflow(c,w,h):
    p=c.post(f"/api/workspaces/{w}/providers",headers=h,json={"provider":"openai","label":"Webhook provider","default_model":"gpt-4o-mini","api_key":"sk-test-webhook-provider-key","input_cost_per_million_usd":1.0,"output_cost_per_million_usd":2.0})
    assert p.status_code==201,p.text
    r=c.post(f"/api/workspaces/{w}/workflows",headers=h,json={"name":"Webhook research","description":"Event-driven research","goal":"Prepare a concise research brief from this authenticated event.","provider_connection_id":p.json()["id"],"model_override":"gpt-4o-mini","free_only":False,"budget_limit_usd":0.05,"max_steps":8,"orchestration_enabled":False,"memory_enabled":False})
    assert r.status_code==201,r.text
    return r.json()

def setup_hook(c,w,wf,h):
    r=c.post(f"/api/workspaces/{w}/workflows/{wf}/webhooks",headers=h,json={"name":"GitHub pushes","event_types":["push","release.published"]})
    assert r.status_code==201,r.text
    return r.json()

def send(c,hook,secret,event="evt-001",kind="push",stamp=None):
    timestamp=str(stamp if stamp is not None else int(time.time()))
    body=json.dumps({"repository":"demo/project","ref":"refs/heads/main"},separators=(",",":")).encode()
    key=hashlib.sha256(secret.encode()).digest()
    signature=hmac.new(key,timestamp.encode()+b"." + body,hashlib.sha256).hexdigest()
    return c.post(hook["delivery_url"],headers={
        "Authorization":f"Bearer {secret}","X-EnvFix-Timestamp":timestamp,
        "X-EnvFix-Event-Id":event,"X-EnvFix-Event-Type":kind,
        "X-EnvFix-Signature":"sha256="+signature,"Content-Type":"application/json",
    },content=body)

def test_webhook_enqueue_is_durable_and_duplicate_event_is_ignored(webhook_client):
    c,factory=webhook_client;a,h=register(c,"webhook-owner@example.com");w=a["workspace"]["id"];wf=setup_workflow(c,w,h);hook=setup_hook(c,w,wf["id"],h);secret=hook.pop("secret")
    first=send(c,hook,secret);again=send(c,hook,secret)
    assert first.status_code==200,first.text
    assert first.json()["accepted"] and not first.json()["duplicate"]
    assert again.status_code==200 and again.json()["duplicate"] and again.json()["delivery_id"]==first.json()["delivery_id"]
    with factory() as db:
        import models
        from webhook_models import AgentWorkflowWebhookDelivery
        assert db.query(models.AgentTask).filter_by(workspace_id=w).count()==1
        run=db.query(models.AgentWorkflowRun).filter_by(workflow_id=wf["id"]).one()
        delivery=db.query(AgentWorkflowWebhookDelivery).filter_by(workflow_id=wf["id"]).one()
        task=db.query(models.AgentTask).filter_by(id=run.task_id).one()
        assert task.context_json["trigger"]=="webhook" and task.context_json["webhook_event"]["type"]=="push"
        assert delivery.status=="accepted" and delivery.run_id==run.id and len(delivery.payload_sha256)==64
    hist=c.get(f"/api/workspaces/{w}/workflows/{wf['id']}/webhooks/{hook['id']}/deliveries",headers=h)
    assert hist.status_code==200 and len(hist.json())==1 and "secret" not in hist.json()[0]

def test_webhook_rejects_invalid_token_stale_timestamp_and_disallowed_event(webhook_client):
    c,_=webhook_client;a,h=register(c,"webhook-security@example.com");w=a["workspace"]["id"];wf=setup_workflow(c,w,h);hook=setup_hook(c,w,wf["id"],h);secret=hook.pop("secret")
    assert send(c,hook,"wrong").status_code==401
    tampered=c.post(hook["delivery_url"],headers={
        "Authorization":f"Bearer {secret}","X-EnvFix-Timestamp":str(int(time.time())),
        "X-EnvFix-Event-Id":"tampered-event","X-EnvFix-Event-Type":"push",
        "X-EnvFix-Signature":"sha256="+"0"*64,
    },content=b'{"tampered":true}')
    assert tampered.status_code==401
    assert send(c,hook,secret,stamp=int(time.time())-600).status_code==401
    assert send(c,hook,secret,kind="admin.delete").status_code==422
    assert send(c,hook,secret,event="../bad").status_code==400

def test_webhook_secret_rotation_revokes_previous_and_list_never_returns_secret(webhook_client):
    c,_=webhook_client;a,h=register(c,"webhook-rotate@example.com");w=a["workspace"]["id"];wf=setup_workflow(c,w,h);hook=setup_hook(c,w,wf["id"],h);old=hook["secret"]
    listed=c.get(f"/api/workspaces/{w}/workflows/{wf['id']}/webhooks",headers=h)
    assert listed.status_code==200 and "secret" not in listed.json()[0]
    rotated=c.post(f"/api/workspaces/{w}/workflows/{wf['id']}/webhooks/{hook['id']}/rotate-secret",headers=h)
    assert rotated.status_code==200
    assert send(c,hook,old).status_code==401
    assert send(c,hook,rotated.json()["secret"]).status_code==200

def test_webhook_is_workspace_scoped_and_body_size_is_bounded(webhook_client):
    c,_=webhook_client;a,h=register(c,"webhook-scope@example.com");other,oh=register(c,"webhook-outsider@example.com");w=a["workspace"]["id"];wf=setup_workflow(c,w,h);hook=setup_hook(c,w,wf["id"],h)
    url=f"/api/workspaces/{w}/workflows/{wf['id']}/webhooks"
    assert c.get(url,headers=oh).status_code==404 and c.get(url).status_code==401
    large=c.post(hook["delivery_url"],headers={"Authorization":f"Bearer {hook['secret']}","X-EnvFix-Timestamp":str(int(time.time())),"X-EnvFix-Event-Id":"large-event","X-EnvFix-Event-Type":"push"},content=b'{"x":"'+b"x"*(25*1024)+b'"}')
    assert large.status_code==413
