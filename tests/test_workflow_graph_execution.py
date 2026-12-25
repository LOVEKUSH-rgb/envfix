"""Durable graph execution, branching, approval and resume coverage."""
import sys
from pathlib import Path
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path: sys.path.insert(0, str(BACKEND_DIR))
import models
from database import Base
from workflow_execution import execute_workflow_graph

@pytest.fixture()
def graph_db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = factory()
    workspace = models.Organization(name="Graph", admin_api_key="graph-admin-key")
    user = models.User(email="graph@example.com", full_name="Graph", password_hash="test")
    db.add_all([workspace, user]); db.commit()
    task = models.AgentTask(
        id="graph-task-0001", workspace_id=workspace.id, created_by_user_id=user.id,
        title="Graph", goal="Run a graph safely.", status="running",
        context_json={}, worker_id="graph-worker", attempt_count=1,
    )
    db.add(task); db.commit()
    yield db, task
    db.close(); Base.metadata.drop_all(bind=engine); engine.dispose()

def task_input(task):
    return {"id":task.id,"worker_id":"graph-worker","workspace_id":task.workspace_id,
        "created_by_user_id":task.created_by_user_id,"title":task.title,"goal":task.goal,
        "context":{"workflow_id":"workflow-1","workflow_run_id":"run-1"},
        "budget_limit_usd":None,"provider_connection_id":"provider-1","max_steps":8}

def test_linear_graph_executes_nodes_in_order_and_checkpoints(graph_db):
    db, task = graph_db
    graph={"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"one","type":"agent.execute","label":"One","config":{"instruction":"First"}},
        {"id":"two","type":"agent.execute","label":"Two","config":{"instruction":"Second"}}],
        "edges":[{"source":"start","target":"one"},{"source":"one","target":"two"}]}
    calls=[]
    def execute(node_input, session, checkpoint_prefix=""):
        calls.append(node_input["goal"])
        return {"content":"result "+node_input['goal'],"usage":{"prompt_tokens":2,"completion_tokens":3,"total_tokens":5,"estimated_cost_usd":0.001}}
    result=execute_workflow_graph(task_input(task),db,graph,execute)
    assert calls == ["First","Second"]
    assert [x["status"] for x in result["workflow_graph"]["nodes"]] == ["completed","completed","completed"]
    assert db.query(models.AgentTaskCheckpoint).filter_by(task_id=task.id).count() == 4

def test_condition_routes_only_matching_branch_and_marks_other_skipped(graph_db):
    db, task = graph_db
    graph={"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"check","type":"agent.execute","label":"Check","config":{"instruction":"Check"}},
        {"id":"condition","type":"condition","label":"Condition","config":{"expression":'content contains "approved"'}},
        {"id":"yes","type":"agent.execute","label":"Yes","config":{"instruction":"YES"}},
        {"id":"no","type":"agent.execute","label":"No","config":{"instruction":"NO"}}],
        "edges":[{"source":"start","target":"check"},{"source":"check","target":"condition"},
        {"source":"condition","target":"yes","label":"true"},{"source":"condition","target":"no","label":"false"}]}
    calls=[]
    def execute(node_input, session, checkpoint_prefix=""):
        calls.append(node_input["goal"])
        return {"content":"approved","usage":{}}
    result=execute_workflow_graph(task_input(task),db,graph,execute)
    assert calls == ["Check","YES"]
    statuses={item["id"]:item["status"] for item in result["workflow_graph"]["nodes"]}
    assert statuses["yes"] == "completed" and statuses["no"] == "skipped"

def test_approval_gate_pauses_and_resumes_without_repeating_prior_node(graph_db):
    db, task = graph_db
    graph={"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"one","type":"agent.execute","label":"One","config":{"instruction":"First"}},
        {"id":"gate","type":"approval","label":"Review","config":{}},
        {"id":"two","type":"agent.execute","label":"Two","config":{"instruction":"Second"}}],
        "edges":[{"source":"start","target":"one"},{"source":"one","target":"gate"},{"source":"gate","target":"two"}]}
    calls=[]
    def execute(node_input, session, checkpoint_prefix=""):
        calls.append(node_input["goal"])
        return {"content":"done","usage":{}}
    paused=execute_workflow_graph(task_input(task),db,graph,execute)
    assert paused["__task_status"] == "waiting_approval"
    approval=db.query(models.AgentTaskApproval).filter_by(task_id=task.id).one()
    approval.status="approved"; db.commit()
    result=execute_workflow_graph(task_input(task),db,graph,execute)
    assert calls == ["First","Second"]
    assert result["content"] == "Workflow graph completed successfully."

def test_retry_reuses_completed_node_checkpoint(graph_db):
    db, task = graph_db
    graph={"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"one","type":"agent.execute","label":"One","config":{"instruction":"First"}},
        {"id":"two","type":"agent.execute","label":"Two","config":{"instruction":"Second"}}],
        "edges":[{"source":"start","target":"one"},{"source":"one","target":"two"}]}
    calls=[]
    def fail_second(node_input, session, checkpoint_prefix=""):
        calls.append(node_input["goal"])
        if node_input["goal"] == "Second": raise RuntimeError("transient")
        return {"content":"first complete","usage":{}}
    with pytest.raises(RuntimeError):
        execute_workflow_graph(task_input(task),db,graph,fail_second)
    def retry(node_input, session, checkpoint_prefix=""):
        calls.append(node_input["goal"])
        return {"content":"second complete","usage":{}}
    result=execute_workflow_graph(task_input(task),db,graph,retry)
    assert calls == ["First","Second","Second"]
    assert result["content"] == "Workflow graph completed successfully."

def test_unknown_node_cost_remains_unknown_in_graph_result(graph_db):
    db, task = graph_db
    graph={"version":1,"nodes":[
        {"id":"start","type":"trigger.manual","label":"Start","config":{}},
        {"id":"agent","type":"agent.execute","label":"Agent","config":{"instruction":"Run"}}],
        "edges":[{"source":"start","target":"agent"}]}
    def execute(node_input, session, checkpoint_prefix=""):
        return {"content":"done","usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2,"estimated_cost_usd":None}}
    result=execute_workflow_graph(task_input(task),db,graph,execute)
    assert result["usage"]["estimated_cost_usd"] is None
