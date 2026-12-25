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
    for element_id in ("aiChatWorkspace", "providerSettings", "providerForm", "chatNewConversation", "skillLibrary", "skillUploadForm", "taskForm", "projectWorkspace", "projectCreateForm", "toolGateway", "toolGrantForm", "evaluationForm", "inviteForm", "logout"):
        assert f'id="{element_id}"' in HTML


def test_workspace_shell_has_responsive_navigation_and_layout():
    assert ".app-sidebar" in HTML
    assert "@media(max-width:760px)" in HTML
    assert "overflow-x:auto" in HTML


def test_feature_pages_have_direct_start_actions_for_existing_controls():
    for marker in (
        'overview:{label:"Connect your first model",route:"models",target:"providerForm"}',
        'chat:{label:"New conversation",click:"chatNewConversation"}',
        'models:{label:"Add provider",target:"providerForm"}',
        'skills:{label:"Import a skill",target:"skillUploadForm"}',
        'agents:{label:"Create an agent task",target:"taskForm"}',
        'projects:{label:"Create a project",target:"projectCreateForm"}',
        'tools:{label:"Review tool access",target:"toolGrantForm"}',
        'evaluations:{label:"Run an evaluation",target:"evaluationForm"}',
        'settings:{label:"Invite a member",target:"inviteForm"}',
    ):
        assert marker in HTML
    assert 'actionButton.dataset.actionTarget=action.target' in HTML
    assert 'focusPageTarget(button.dataset.actionTarget)' in HTML


def test_workspace_pages_support_deep_links_and_browser_history():
    assert 'history.pushState({envfixRoute:route},"",nextHash)' in HTML
    assert 'location.hash.startsWith("#workspace/")' in HTML
    assert 'window.addEventListener("popstate",syncRouteFromLocation)' in HTML
    assert 'window.addEventListener("hashchange",syncRouteFromLocation)' in HTML


def test_feature_panels_use_consistent_responsive_layout():
    assert 'node.classList.add("feature-panel")' in HTML
    assert 'node.dataset.panelRoute=route' in HTML
    assert '.page-content{display:grid;grid-template-columns:repeat(12,minmax(0,1fr))' in HTML
    assert '.feature-panel[data-panel-size="half"]' in HTML
    assert '@media(max-width:900px){.feature-panel[data-panel-size="half"]{grid-column:1/-1}}' in HTML


def test_overview_introduction_and_feature_directory_span_the_content_grid():
    assert '.app-page[data-page="overview"] .app-overview-intro,.app-page[data-page="overview"] .feature-directory{grid-column:1/-1}' in HTML
