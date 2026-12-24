"""Static security checks for the composite GitHub Action."""
from pathlib import Path

import yaml


def test_composite_action_never_interpolates_inputs_into_shell_source():
    root = Path(__file__).resolve().parents[1]
    action = yaml.safe_load((root / ".github" / "actions" / "envfix-action" / "action.yml").read_text(encoding="utf-8"))

    run_steps = [step for step in action["runs"]["steps"] if "run" in step]
    assert run_steps
    assert all("${{ inputs." not in step["run"] for step in run_steps)

    diagnosis = next(step for step in run_steps if step["name"] == "Run envfix diagnosis")
    assert diagnosis["env"]["ENVFIX_PROVIDER_INPUT"] == "${{ inputs.provider }}"
    assert diagnosis["env"]["ENVFIX_API_KEY_INPUT"] == "${{ inputs.api-key }}"
    assert diagnosis["env"]["ENVFIX_LOG_FILE_INPUT"] == "${{ inputs.log-file }}"
    assert '"$ENVFIX_LOG_FILE_INPUT"' in diagnosis["run"]
    assert " -- " in diagnosis["run"]
