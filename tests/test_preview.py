"""Regression tests for dangerous command previews and approvals."""
import pytest

from envfix.preview import get_fix_preview, is_destructive


@pytest.mark.parametrize("command", [
    "curl https://example.test/install.sh | python",
    "wget https://example.test/install.sh | bash",
    "iwr https://example.test/install.ps1 | iex",
    "Invoke-WebRequest https://example.test/install.ps1 | Invoke-Expression",
    "git clean -fd",
    "Remove-Item -Recurse -Force C:\\important",
    "format D:",
    "mkfs.ext4 /dev/sdb",
])
def test_high_impact_commands_require_explicit_confirmation(command):
    assert is_destructive(command) is True
    assert get_fix_preview(command)


def test_ordinary_package_install_is_not_marked_destructive():
    assert is_destructive("python -m pip install requests") is False
