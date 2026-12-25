"""Regression checks for the authenticated EnvFix workspace navigation."""
from pathlib import Path


HTML = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")


def test_workspace_shell_exposes_all_primary_product_areas():
    for route in ("overview", "chat", "models", "skills", "agents", "projects", "tools", "evaluations", "settings"):
        assert f'id:"{route}"' in HTML
    assert "initializeWorkspaceShell()" in HTML
    assert 'sidebar.setAttribute("aria-label","Main navigation")' in HTML
    assert 'nav.setAttribute("aria-label","Workspace pages")' in HTML


def test_workspace_guides_explain_safe_feature_usage():
    assert "How to use this page" in HTML
    assert "Imported instructions are untrusted" in HTML
    assert "approval remains a separate action" in HTML
    assert "no paid fallback" in HTML


def test_workspace_navigation_keeps_existing_feature_controls():
    for element_id in ("aiChatWorkspace", "providerSettings", "skillLibrary", "taskForm", "projectWorkspace", "toolGateway", "evaluationForm", "logout"):
        assert f'id="{element_id}"' in HTML


def test_workspace_shell_has_responsive_navigation_and_layout():
    assert ".app-sidebar" in HTML
    assert "@media(max-width:760px)" in HTML
    assert "overflow-x:auto" in HTML
