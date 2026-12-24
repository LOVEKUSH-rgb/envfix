"""Tests that the pre-commit hook validates staged source, not working-tree edits."""
import subprocess

import pytest

from envfix.hook import run_hook_check


def _init_repo(path):
    subprocess.run(["git", "init", str(path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(path), "config", "user.email", "test@example.test"], check=True)
    subprocess.run(["git", "-C", str(path), "config", "user.name", "EnvFix Test"], check=True)


def test_hook_rejects_invalid_staged_python_even_if_worktree_is_fixed(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    source = repo / "broken.py"
    source.write_text("""def broken(:
    pass
""", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "broken.py"], check=True)
    source.write_text("""def fixed():
    return True
""", encoding="utf-8")
    monkeypatch.chdir(repo)

    with pytest.raises(SystemExit) as exc:
        run_hook_check()
    assert exc.value.code == 1


def test_hook_accepts_valid_staged_python_even_if_worktree_has_unstaged_error(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    source = repo / "valid.py"
    source.write_text("""def valid():
    return True
""", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "valid.py"], check=True)
    source.write_text("def broken(:", encoding="utf-8")
    monkeypatch.chdir(repo)

    run_hook_check()
