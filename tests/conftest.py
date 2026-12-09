"""
Shared pytest fixtures — the whole suite is hermetic (no MongoDB server needed).

Strategy
--------
* Server side: `database.MongoRepository` is swapped for a mongomock-backed
  subclass *before* `pulseChecker` is imported, so the dashboard app builds
  against an in-memory database.
* Client side: `ScriptTracker._repository_override` (the B15 test seam) is
  pointed at a mongomock-backed `_MongoRepository` built via `object.__new__`
  (bypassing the real singleton's connection attempt entirely).
"""
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVER_DIR = ROOT / "server"

for _p in (str(ROOT), str(SERVER_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import mongomock
import pytest


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def mongo_reachable(host: str = "localhost", port: int = 27017, timeout: float = 0.4) -> bool:
    """True when a MongoDB server accepts connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


requires_mongo = pytest.mark.skipif(
    not mongo_reachable(), reason="needs a real MongoDB on localhost:27017"
)


def insert_run(repo, script_name: str, status: str = "SUCCESS",
               run_number: int = 1, **extra):
    """Insert a run document directly (used by dashboard route tests)."""
    from datetime import datetime, timezone
    doc = {
        "script_name": script_name,
        "group": None,
        "run_number": run_number,
        "start_time": datetime.now(timezone.utc),
        "status": status,
        "sys_info": {"os": "Windows", "python_version": "3.12.0", "node": "test-node"},
        "requests": {"200": 3},
        "meta_info": {},
        "custom_fields": {},
        **extra,
    }
    return repo.db.runs.insert_one(doc).inserted_id


# ---------------------------------------------------------------------------
# Server-side fixtures (mongomock-backed dashboard)
# ---------------------------------------------------------------------------

def _fake_server_repo_class():
    import database

    class FakeMongoRepository(database.MongoRepository):
        """mongomock-backed stand-in; pure-Python get_latest_runs()."""

        def __init__(self, config=None, uri=None, db_name=None):
            from config import CONFIG
            cfg = config or CONFIG
            self.uri = uri or cfg.MONGO_URI
            self.db_name = db_name or cfg.DB_NAME
            self.client = mongomock.MongoClient()
            self.db = self.client[self.db_name]
            self._setup_indexes()

        def get_latest_runs(self):
            # Pure-Python equivalent of the $sort/$group aggregation so this
            # works regardless of mongomock's aggregate() support level.
            latest: dict = {}
            for run in self.db.runs.find():
                name = run.get("script_name")
                current = latest.get(name)
                if (current is None
                        or (run.get("start_time") is not None
                            and (current.get("start_time") is None
                                 or run["start_time"] > current["start_time"]))):
                    latest[name] = run
            return list(latest.values())

    return FakeMongoRepository


# Swap the repository class at conftest import time (permanently) so that ANY
# import of pulseChecker -- whenever it happens, in any test order -- binds the
# mongomock-backed fake.  This keeps the suite hermetic and, critically, stops
# create_app() from opening a real pymongo client (and hanging on pymongo's
# server-selection wait) when a test imports the module out of fixture order.
import database

REAL_REPOSITORY = database.MongoRepository        # genuine class, for the B19 tests
database.MongoRepository = _fake_server_repo_class()


@pytest.fixture(scope="session")
def server_app():
    """The dashboard Flask app, built against mongomock (hermetic import)."""
    import pulseChecker  # module-level create_app() runs here, once (KI-7)
    return pulseChecker.app


@pytest.fixture()
def web(server_app):
    """Flask test client over a freshly cleaned database."""
    app = server_app
    app.mongo_repo.db.runs.drop()
    app.mongo_repo.db.counters.drop()
    app.testing = True
    return app.test_client()


# ---------------------------------------------------------------------------
# Client-side fixture (mongomock repository via the B15 override seam)
# ---------------------------------------------------------------------------

@pytest.fixture()
def client_repo(monkeypatch):
    """mongomock-backed repository injected through ScriptTracker._repository_override."""
    import client.pulse_tracker as pt

    fake = object.__new__(pt._MongoRepository)
    fake.client = mongomock.MongoClient()
    fake.db = fake.client["panopticon"]
    fake._setup_indexes()
    monkeypatch.setattr(pt.ScriptTracker, "_repository_override", fake)
    return fake