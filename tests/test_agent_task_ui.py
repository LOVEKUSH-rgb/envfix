"""Regression checks for the durable agent task control center."""
from pathlib import Path


def test_task_form_exposes_runtime_controls_and_does_not_force_one_step():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")

    assert 'id="taskMaxSteps"' in html
    assert 'id="taskMemoryEnabled"' in html
    assert 'id="taskOrchestrationEnabled"' in html
    assert 'max_steps:Number($("taskMaxSteps").value)' in html
    assert 'memory_enabled:$("taskMemoryEnabled").checked' in html
    assert 'orchestration_enabled:$("taskOrchestrationEnabled").checked' in html
    assert "max_steps:1" not in html


def test_task_history_exposes_retry_cancellation_timeline_and_checkpoints():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")

    assert '"/retry"' in html
    assert '"/cancel"' in html
    assert '"/checkpoints"' in html
    assert "Execution timeline" in html
    assert "Last heartbeat:" in html
    assert "Completed checkpoints" in html
    assert 'setInterval(()=>{if(document.visibilityState==="visible")refreshTasks()},5000)' in html


def test_task_control_center_exposes_human_approval_decisions():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")
    assert 'api(base+"/approvals")' in html
    assert '"/approvals/"+encodeURIComponent(approval.id)+"/decision"' in html
    assert "Approve exact action" in html
    assert "Reject action" in html
    assert "Waiting for your approval" in html


def test_task_creation_can_bind_a_project_and_explicit_model_override():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")

    assert 'id="taskProject"' in html
    assert 'model:$("modelOverride").value.trim()||null' in html
    assert 'context:$("taskProject").value?{project_id:$("taskProject").value}:{}' in html
    assert 'const taskProjectSelect=$("taskProject")' in html
    assert "Choose a project so the agent can inspect its files" in html

