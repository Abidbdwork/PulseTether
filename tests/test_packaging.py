"""KI-1 + B22: packaging and repository hygiene."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _req_packages() -> set:
    text = (ROOT / "server" / "req.txt").read_text(encoding="utf-8")
    return {
        re.split(r"[><=!~\[]", line.strip())[0].strip().lower()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def test_req_txt_has_real_runtime_deps():
    """KI-1: every package the code imports is declared."""
    pkgs = _req_packages()
    for needed in ("flask", "pymongo", "waitress", "requests", "w3lib"):
        assert needed in pkgs, f"{needed} missing from server/req.txt"


def test_req_txt_dead_deps_removed():
    """KI-1: fastapi/psutil/python-multipart were never imported."""
    pkgs = _req_packages()
    for dead in ("fastapi", "psutil", "python-multipart"):
        assert dead not in pkgs


def test_dev_requirements_pull_runtime_and_test_deps():
    text = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
    assert "-r server/req.txt" in text
    assert "pytest" in text
    assert "mongomock" in text


def test_repo_hygiene_files_exist():
    """B22: .gitignore, pytest.ini, tests/, BUGS.md, LICENSE all present."""
    assert (ROOT / ".gitignore").exists()
    assert (ROOT / "pytest.ini").exists()
    assert (ROOT / "requirements-dev.txt").exists()
    assert (ROOT / "tests").is_dir()
    assert (ROOT / "BUGS.md").exists()
    assert (ROOT / "LICENSE").exists()


def test_gitignore_covers_artifacts():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("__pycache__", ".venv", "*.log", ".pytest_cache"):
        assert pattern in text