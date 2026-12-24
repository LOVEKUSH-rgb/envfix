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
