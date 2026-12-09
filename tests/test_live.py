"""Integration smoke tests against a REAL MongoDB.

Auto-skipped when nothing is listening on localhost:27017 (see
``conftest.requires_mongo``).  Start one with:

    docker run -d --name pulsetether-mongo -p 27017:27017 mongo:7
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import requires_mongo

# Point the client at a real local MongoDB by default (the client config only
# reads env vars, and an empty MONGO_URI would not reach localhost).
os.environ.setdefault("MONGO_URI", "mongodb://localhost:27017")
os.environ.setdefault("DB_NAME", "panopticon")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@requires_mongo
def test_client_roundtrip_real_mongo():
    import client.pulse_tracker as pt

    repo = pt._MongoRepository()          # real singleton, real connection
    before = repo.db.runs.count_documents({"script_name": "live_probe"})
    with pt.ScriptTracker("live_probe", group="examples"):
        pass
    after = repo.db.runs.count_documents({"script_name": "live_probe"})
    assert after == before + 1


@requires_mongo
def test_dashboard_latest_runs_real_mongo():
    sys.path.insert(0, str(ROOT / "server"))
    from database import MongoRepository

    repo = MongoRepository()
    repo.db.runs.insert_one({
        "script_name": "live_dashboard",
        "start_time": datetime.now(timezone.utc),
        "status": "SUCCESS",
    })
    latest = repo.get_latest_runs()
    assert any(d.get("script_name") == "live_dashboard" for d in latest)