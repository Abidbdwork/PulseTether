"""Dashboard routes: KI-4, KI-6, KI-9, B18 + health/error contracts."""
import pytest

from conftest import insert_run


def test_dashboard_renders_runs(web, server_app):
    insert_run(server_app.mongo_repo, "demo_script")
    resp = web.get("/")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "demo_script" in body
    assert 'http-equiv="refresh"' in body      # index auto-refresh (pre-existing)


def test_error_page_renders(web, server_app, monkeypatch):
    """KI-4: the dashboard's 500 branch renders error.html (was TemplateNotFound)."""
    def boom():
        raise RuntimeError("mongo exploded")

    monkeypatch.setattr(server_app.mongo_repo, "get_latest_runs", boom)
    resp = web.get("/")
    assert resp.status_code == 500
    body = resp.data.decode("utf-8")
    assert "Unable to load dashboard data" in body
    assert "Back to Dashboard" in body


@pytest.mark.parametrize("qs", ["per_page=0", "per_page=-5", "per_page=999999", "per_page=abc"])
def test_per_page_clamping(web, server_app, qs):
    """KI-6: hostile per_page values must not 500 (old: ZeroDivisionError)."""
    for i in range(3):
        insert_run(server_app.mongo_repo, "paged_script", run_number=i + 1)
    resp = web.get(f"/script/paged_script?{qs}")
    assert resp.status_code == 200


def test_old_formula_would_divide_by_zero():
    total = 5
    with pytest.raises(ZeroDivisionError):
        _ = (total + 0 - 1) // 0     # documents the pre-fix behaviour


def test_detail_pagination_links(web, server_app):
    """KI-9: page links are rendered when there is more than one page."""
    for i in range(5):
        insert_run(server_app.mongo_repo, "history_script", run_number=i + 1)
    resp = web.get("/script/history_script?per_page=2")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "?page=2&per_page=2" in body       # 5 runs / 2 per page = 3 pages
    assert "?page=3&per_page=2" in body


def test_detail_auto_refresh(web, server_app):
    """B18: the detail page carries the refresh meta tag too."""
    insert_run(server_app.mongo_repo, "fresh_script")
    resp = web.get("/script/fresh_script")
    assert resp.status_code == 200
    assert 'http-equiv="refresh"' in resp.data.decode("utf-8")


def test_detail_running_run_no_bogus_s(web, server_app):
    """KI-13a (rendered): an in-flight run (duration_sec is None) must show
    'Running...' and never the old 'Running...s' artifact."""
    insert_run(server_app.mongo_repo, "inflight_script",
               status="RUNNING", duration_sec=None)
    resp = web.get("/script/inflight_script")
    assert resp.status_code == 200
    body = resp.data.decode("utf-8")
    assert "Running..." in body
    assert "Running...s" not in body


def test_detail_404_for_unknown_script(web):
    resp = web.get("/script/nope")
    assert resp.status_code == 404
    assert resp.get_json()["error"] == "Script not found"


def test_http_error_handler_returns_json(web):
    resp = web.get("/does/not/exist")
    assert resp.status_code == 404
    assert resp.get_json()["error"]


def test_health_endpoints(web):
    r1 = web.get("/health/liveness")
    assert r1.status_code == 200 and r1.get_json()["status"] == "ok"
    r2 = web.get("/health/readiness")
    assert r2.status_code == 200 and r2.get_json()["status"] == "ready"


def test_security_headers_present(web):
    resp = web.get("/health/liveness")
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert "X-Request-ID" in resp.headers