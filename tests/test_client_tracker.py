"""Client tracker behaviour — B15 (seam), B16 (status resolution), KI-8
(process hooks installed once), KI-10 (HTTP counted once), B21 (run numbers).

All tests are hermetic: the mongomock repository is injected through
``ScriptTracker._repository_override`` (the B15 test seam), so no MongoDB
server is required.
"""
import threading

import pytest

import client.pulse_tracker as pt


# ---------------------------------------------------------------------------
# B15 — the repository seam works end-to-end
# ---------------------------------------------------------------------------

def test_override_seam_records_run(client_repo):
    with pt.ScriptTracker("seam_probe", group="examples"):
        pass
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "seam_probe"][0]
    assert doc["status"] == "SUCCESS"
    assert doc["group"] == "examples"
    assert doc["run_number"] == 1


def test_import_does_not_connect():
    """B15: importing the module must not require a reachable MongoDB."""
    import subprocess
    import sys
    from conftest import ROOT

    code = "import client.pulse_tracker as pt; print('IMPORT_OK')"
    proc = subprocess.run([sys.executable, "-c", code],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 0, proc.stderr
    assert "IMPORT_OK" in proc.stdout


# ---------------------------------------------------------------------------
# KI-10 — every HTTP response is counted exactly once
# ---------------------------------------------------------------------------

def test_manual_record_request_counts_each_call(client_repo):
    class FakeRes:
        status_code = 200

    with pt.ScriptTracker("count_probe", group="examples") as tracker:
        tracker.record_request(FakeRes())
        tracker.record_request(FakeRes())
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "count_probe"][0]
    assert doc["requests"]["200"] == 2


def test_auto_track_counts_once(client_repo, monkeypatch):
    """The auto-patched Session.send records a response once; the old example
    double-counted by ALSO calling record_request() manually (KI-10)."""
    import requests

    class FakeResp:
        status_code = 200

    def fake_send(self_, request, **kw):
        return FakeResp()

    # Patch Session.send BEFORE entering, so the tracker wraps the fake.
    monkeypatch.setattr(requests.Session, "send", fake_send)
    with pt.ScriptTracker("auto_probe", group="examples"):
        requests.Session().get("https://example.invalid/x")

    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "auto_probe"][0]
    assert doc["requests"].get("200") == 1     # exactly once


# ---------------------------------------------------------------------------
# KI-8 — process hooks installed once, live-tracker registry add/remove
# ---------------------------------------------------------------------------

def test_live_tracker_registry(client_repo):
    baseline = len(pt._LIVE_TRACKERS)
    with pt.ScriptTracker("hook_a", group="examples"):
        assert len(pt._LIVE_TRACKERS) == baseline + 1
        with pt.ScriptTracker("hook_b", group="examples"):
            assert len(pt._LIVE_TRACKERS) == baseline + 2
    assert len(pt._LIVE_TRACKERS) == baseline


def test_excepthook_installed_once(client_repo):
    """Creating many trackers must not nest threading.excepthook layers."""
    ids = []
    for i in range(3):
        pt.ScriptTracker(f"hook_probe_{i}", group="examples")  # __init__ installs hooks
        ids.append(id(threading.excepthook))
    assert len(set(ids)) == 1


# ---------------------------------------------------------------------------
# B16 — TERMINATED survives a KeyboardInterrupt through __exit__
# ---------------------------------------------------------------------------

def test_terminated_not_clobbered(client_repo):
    tracker = pt.ScriptTracker("term_probe", group="examples")
    tracker.__enter__()
    tracker._mark_terminated(reason="simulated SIGTERM")
    tracker.__exit__(KeyboardInterrupt, KeyboardInterrupt(), None)

    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "term_probe"][0]
    assert doc["status"] == "TERMINATED"
    assert "simulated SIGTERM" in doc.get("termination_reason", "")


# ---------------------------------------------------------------------------
# Status resolution (success / failure / custom)
# ---------------------------------------------------------------------------

def test_failure_status_and_traceback(client_repo):
    with pytest.raises(ValueError):
        with pt.ScriptTracker("fail_probe", group="examples"):
            raise ValueError("boom")
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "fail_probe"][0]
    assert doc["status"] == "FAILED"
    assert "ValueError" in doc["error"]


def test_custom_status_preserved(client_repo):
    with pt.ScriptTracker("warn_probe", group="examples") as tracker:
        tracker.set(status="WARNING")
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "warn_probe"][0]
    assert doc["status"] == "WARNING"


# ---------------------------------------------------------------------------
# Decorator patterns
# ---------------------------------------------------------------------------

def test_decorator_with_parens(client_repo):
    @pt.ScriptTracker(script_name="decorated_probe", group="examples")
    def job():
        return 7

    assert job() == 7
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "decorated_probe"][0]
    assert doc["status"] == "SUCCESS"


@pt.ScriptTracker
def bare_decorated_job():
    """Bare decorator on a MODULE-LEVEL function.

    __init__ derives script_name from ``func.__qualname__.split('.')[0]``
    (pulse_tracker.py:259), which equals the function name only when the
    function is defined at module scope -- exactly the real usage in examples/.
    """
    return 1


def test_decorator_no_parens(client_repo):
    assert bare_decorated_job() == 1
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "bare_decorated_job"][0]
    assert doc["status"] == "SUCCESS"


# ---------------------------------------------------------------------------
# B21 — run numbers auto-increment per script
# ---------------------------------------------------------------------------

def test_run_number_increments(client_repo):
    for _ in range(3):
        with pt.ScriptTracker("seq_probe", group="examples"):
            pass
    nums = sorted(d["run_number"] for d in client_repo.db.runs.find()
                  if d["script_name"] == "seq_probe")
    assert nums == [1, 2, 3]


# ---------------------------------------------------------------------------
# Overwrite API + ContextVar stack
# ---------------------------------------------------------------------------

def test_helpers_and_patch(client_repo):
    with pt.ScriptTracker("helper_probe", group="examples") as tracker:
        tracker.set_meta(env="test")
        tracker.set_custom(x=1)
        pt.ScriptTracker.patch(y=2)          # routed to custom_fields
    doc = [d for d in client_repo.db.runs.find()
           if d["script_name"] == "helper_probe"][0]
    assert doc["meta_info"] == {"env": "test"}
    assert doc["custom_fields"] == {"x": 1, "y": 2}


def test_get_active_contextvar(client_repo):
    with pt.ScriptTracker("cv_probe", group="examples") as outer:
        assert pt.ScriptTracker.get_active() is outer
        with pt.ScriptTracker("cv_inner", group="examples") as inner:
            assert pt.ScriptTracker.get_active() is inner
        assert pt.ScriptTracker.get_active() is outer
    assert pt.ScriptTracker.get_active() is None