"""Tests that shared bug reports redact all model-generated fields."""
from pathlib import Path

from envfix import main as cli_main


def test_share_redacts_diagnosis_and_fix_commands(tmp_path, monkeypatch):
    import envfix.context
    import envfix.logger

    entry = {
        "timestamp": "2026-12-24T00:00:00",
        "original_command": "python build.py",
        "error_text": "OPENAI_API_KEY=opaque_error_key_value_1234567890",
        "diagnosis": "The leaked GITHUB_TOKEN=opaque_github_token_value_1234567890 caused the failure.",
        "fix_command": [
            "echo GROQ_API_KEY=opaque_groq_key_value_1234567890",
            "curl https://example.test -H 'Authorization: Bearer opaque_token_value_123456789012345'",
        ],
    }
    monkeypatch.setattr(envfix.logger, "get_history", lambda: [entry])
    monkeypatch.setattr(envfix.context, "extract_context", lambda text: None)
    monkeypatch.chdir(tmp_path)

    cli_main.share_cmd(0)

    report = (Path(tmp_path) / "bug_report.md").read_text(encoding="utf-8")
    for secret in (
        "opaque_error_key_value_1234567890",
        "opaque_github_token_value_1234567890",
        "opaque_groq_key_value_1234567890",
        "opaque_token_value_123456789012345",
    ):
        assert secret not in report
    assert "[REDACTED" in report


def test_fix_commands_are_redacted_before_community_sharing():
    commands = cli_main._redact_fix_for_sharing([
        "echo OPENAI_API_KEY=opaque_openai_key_value_1234567890",
        "curl https://example.test -H 'Authorization: Bearer opaque_token_value_123456789012345'",
    ])
    combined = "\n".join(commands)
    assert "opaque_openai_key_value_1234567890" not in combined
    assert "opaque_token_value_123456789012345" not in combined
    assert "[REDACTED" in combined
