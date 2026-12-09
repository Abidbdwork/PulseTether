"""KI-13a/b + KI-9 template-level checks (source assertions; rendered-output
checks live in test_routes.py)."""
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent.parent / "server" / "templates"


def _src(name: str) -> str:
    return (TEMPLATES / name).read_text(encoding="utf-8")


def test_no_bogus_z_suffix():
    """KI-13b: isoformat() already carries +00:00 — no trailing Z allowed."""
    for name in ("index.html", "detail.html"):
        assert "isoformat() }}Z" not in _src(name)


def test_no_running_s_bug():
    """KI-13a: in-flight runs must render 'Running...' — never 'Running...s'."""
    import re
    src = _src("detail.html")
    code = re.sub(r"\{#.*?#\}", "", src, flags=re.DOTALL)   # ignore Jinja comments
    assert "|default('Running...') }}s" not in code
    assert "{% if run.duration_sec is not none %}" in code
    assert "Running...</span>{% endif %}" in code


def test_pagination_block_present():
    """KI-9: detail.html renders the computed pagination."""
    src = _src("detail.html")
    assert "{% if pages and pages > 1 %}" in src
    assert "page-link" in src
    assert "per_page" in src


def test_error_template_exists_and_extends_layout():
    src = _src("error.html")
    assert '{% extends "layout.html" %}' in src
    assert "{{ error" in src