"""Security regression checks for the static EnvFix web bootstrap."""
from pathlib import Path


def test_api_origin_is_static_configuration_not_a_url_query_parameter():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")
    assert '<meta name="envfix-api-base" content="">' in html
    assert 'new URLSearchParams(location.search).get("api")' not in html
    assert "function resolveApiBase()" in html
    assert "EnvFix requires HTTPS for remote API connections." in html


def test_legacy_dashboard_does_not_persist_api_keys_or_render_api_data_as_html():
    dashboard = (Path(__file__).resolve().parents[1] / "envfix-dashboard" / "index.html").read_text(encoding="utf-8")
    assert "localStorage" not in dashboard
    assert "sessionStorage" in dashboard
    assert "innerHTML" not in dashboard


def test_provider_usage_breakdown_labels_partial_cost_estimates():
    html = (Path(__file__).resolve().parents[1] / "envfix-web" / "index.html").read_text(encoding="utf-8")
    assert "item.unpriced_requests>0" in html
    assert "Partial estimate $" in html
    assert "unpriced requests" in html
