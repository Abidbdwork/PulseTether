"""KI-2, KI-3, KI-5, KI-7, KI-11, B17, B19, B20, B21 — server config & wiring.

(part 1 of 2 — packaging-level and config-loading assertions that need no
Flask app; part 2 covers app wiring.  Both live in this module.)
"""
import json
import os
from pathlib import Path
from unittest import mock

import mongomock
import pytest

ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT / "server"


# ---------------------------------------------------------------------------
# KI-2 — config loading is CWD-independent (module-relative, not CWD-relative)
# ---------------------------------------------------------------------------

def test_load_config_from_any_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CONFIG_PATH", raising=False)
    import config
    cfg = config.load_config()          # must NOT depend on the CWD
    assert cfg.DB_NAME == "panopticon"
    assert cfg.MONGO_URI.startswith("mongodb://")


def test_config_path_env_override(tmp_path, monkeypatch):
    custom = tmp_path / "custom.json"
    custom.write_text(json.dumps({
        "mongo_uri": "mongodb://elsewhere:27017",
        "db_name": "alt_db",
        "auto_refresh_sec": 9,
        "dashboard_host": "127.0.0.1",
        "dashboard_port": 9999,
    }), encoding="utf-8")
    monkeypatch.setenv("CONFIG_PATH", str(custom))
    import config
    cfg = config.load_config()
    assert cfg.DB_NAME == "alt_db"
    assert cfg.DASHBOARD_HOST == "127.0.0.1"
    assert cfg.DASHBOARD_PORT == 9999
    assert cfg.AUTO_REFRESH == 9


# ---------------------------------------------------------------------------
# KI-3 — one canonical DB name everywhere
# ---------------------------------------------------------------------------

def test_db_name_alignment(monkeypatch):
    monkeypatch.delenv("DB_NAME", raising=False)
    import config
    from client import pulse_tracker as pt

    shipped = json.loads((SERVER_DIR / "config.json").read_text(encoding="utf-8"))
    assert shipped["db_name"] == "panopticon"
    assert config.CONFIG.DB_NAME == "panopticon"
    assert pt._load_config().DB_NAME == "panopticon"   # client default matches


# ---------------------------------------------------------------------------
# B19 — server-side indexes are actually created on repository init
# ---------------------------------------------------------------------------

def test_indexes_created_on_init(monkeypatch):
    import database
    from conftest import REAL_REPOSITORY
    # database.MongoRepository is now the mongomock fake; B19 is about the
    # GENUINE class, so assert against REAL_REPOSITORY with a mongomock client.
    monkeypatch.setattr(database, "MongoClient",
                        lambda uri, **kw: mongomock.MongoClient(uri))
    with mock.patch.object(REAL_REPOSITORY, "_setup_indexes",
                           autospec=True) as setup:
        REAL_REPOSITORY(uri="mongodb://x", db_name="idx_probe")
    assert setup.called, "_setup_indexes() must run during __init__ (B19)"


def test_indexes_exist_on_mongomock(monkeypatch):
    import database
    from conftest import REAL_REPOSITORY
    monkeypatch.setattr(database, "MongoClient",
                        lambda uri, **kw: mongomock.MongoClient(uri))
    repo = REAL_REPOSITORY(uri="mongodb://x", db_name="idx_probe2")
    try:
        info = repo.db.runs.index_information()
        fields = {list(ix["key"])[0][0] for ix in info.values() if ix.get("key")}
        assert {"script_name", "status"} <= fields
    except (AttributeError, KeyError, NotImplementedError):
        pytest.skip("mongomock index_information() unsupported in this version")


# ---------------------------------------------------------------------------
# B21 — ReturnDocument.AFTER instead of deprecated bare True
# ---------------------------------------------------------------------------

def test_no_deprecated_return_document_true():
    for rel in ("client/pulse_tracker.py", "server/database.py"):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert "return_document=True" not in src, f"{rel} still uses return_document=True"
        if "find_one_and_update" in src:
            assert "ReturnDocument.AFTER" in src, f"{rel} missing ReturnDocument.AFTER"


# ---------------------------------------------------------------------------
# B20 — the client's refresh/webhook knobs are documented as reserved
# ---------------------------------------------------------------------------

def test_client_knobs_documented_as_reserved():
    src = (ROOT / "client" / "pulse_tracker.py").read_text(encoding="utf-8")
    assert "B20: reserved" in src


# ---------------------------------------------------------------------------
# KI-5 — MongoRepository honours injected uri/db_name; env overrides config
# ---------------------------------------------------------------------------

def test_env_overrides_config_file(monkeypatch):
    monkeypatch.setenv("MONGO_URI", "mongodb://envhost:1234")
    monkeypatch.setenv("DB_NAME", "env_db")
    import pulseChecker

    app2 = pulseChecker.create_app()          # builds against the mongomock fake
    assert app2.config["MONGO_URI"] == "mongodb://envhost:1234"
    assert app2.config["DB_NAME"] == "env_db"
    assert app2.mongo_repo.uri == "mongodb://envhost:1234"
    assert app2.mongo_repo.db_name == "env_db"


# ---------------------------------------------------------------------------
# KI-7 / B17 — single app creation, single log handler, module-relative log
# ---------------------------------------------------------------------------

def test_single_app_and_handler(server_app):
    main_src = (SERVER_DIR / "main.py").read_text(encoding="utf-8")
    assert "from pulseChecker import app" in main_src   # KI-7: no 2nd create_app()
    assert "create_app()" not in main_src

    from logging.handlers import RotatingFileHandler
    handlers = [h for h in server_app.logger.handlers
                if isinstance(h, RotatingFileHandler)]
    assert len(handlers) == 1                            # B17/KI-7: exactly one
    expected = os.path.normcase(str(SERVER_DIR / "app.log"))
    assert os.path.normcase(handlers[0].baseFilename) == expected  # B17: next to module


def test_handler_guard_idempotent(server_app):
    """A second create_app() shares the same logger (same Flask name) and must
    NOT attach a duplicate RotatingFileHandler (KI-7 guard)."""
    import pulseChecker
    from logging.handlers import RotatingFileHandler

    app2 = pulseChecker.create_app()
    assert app2.logger is server_app.logger     # loggers are shared by app name
    handlers = [h for h in app2.logger.handlers
                if isinstance(h, RotatingFileHandler)]
    assert len(handlers) == 1                   # guard prevented a duplicate


# ---------------------------------------------------------------------------
# KI-11 — dashboard host/port come from config, nothing hardcoded
# ---------------------------------------------------------------------------

def test_dashboard_host_port_wired():
    main_src = (SERVER_DIR / "main.py").read_text(encoding="utf-8")
    pc_src = (SERVER_DIR / "pulseChecker.py").read_text(encoding="utf-8")
    assert "CONFIG.DASHBOARD_HOST" in main_src
    assert "CONFIG.DASHBOARD_PORT" in main_src
    assert "CONFIG.DASHBOARD_HOST" in pc_src
    assert "port=58220" not in main_src
    assert "port=5000" not in pc_src
    import config
    assert config.CONFIG.DASHBOARD_PORT == 8888
    assert config.CONFIG.DASHBOARD_HOST == "0.0.0.0"


# ---------------------------------------------------------------------------
# B20 — refresh knob has a single source of truth (server config)
# ---------------------------------------------------------------------------

def test_refresh_knob_single_source(server_app, monkeypatch):
    import config
    assert server_app.config["AUTO_REFRESH_INTERVAL"] == config.CONFIG.AUTO_REFRESH

    monkeypatch.setenv("AUTO_REFRESH_INTERVAL", "7")
    import pulseChecker
    app2 = pulseChecker.create_app()
    assert app2.config["AUTO_REFRESH_INTERVAL"] == 7