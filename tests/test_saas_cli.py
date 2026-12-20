"""Smoke tests for EnvFix SaaS CLI commands."""
from typer.testing import CliRunner

from envfix.main import app


def test_workspace_commands_are_registered():
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in ("connect", "account", "disconnect"):
        assert command in result.output
