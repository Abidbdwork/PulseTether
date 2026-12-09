"""End-to-end validation of the ``examples/`` scripts — hermetic.

Each example is executed IN-PROCESS (``runpy.run_path(..., run_name="__main__")``)
against the mongomock repository injected by the ``client_repo`` fixture (the B15
``_repository_override`` seam), with ``requests`` / ``urllib`` stubbed and
``time.sleep`` neutralised, so the suite needs neither a MongoDB server nor
network access and finishes in well under a second.

This is the permanent, CI-runnable replacement for an ad-hoc harness, and it is
what verifies:

* KI-10 -- ``basic_job.py`` counts each HTTP response exactly ONCE
* KI-12 -- ``multi_stage_job.py`` prints ``URL -> <status> | host: <host>``
           (w3lib's parsed ``.hostname``) and records ``step_1`` / ``step_2``
* KI-14 -- every example imports ``client.pulse_tracker`` and runs from any cwd
* B16   -- a worker-thread failure ends ``threaded_workers_demo`` TERMINATED
"""
import contextlib
import io
import runpy
import time
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class _FakeResponse:
    """Stand-in HTTP response so no network access is required."""

    def __init__(self, status_code=200):
        self.status_code = status_code


def _run_example(monkeypatch, name: str) -> str:
    """Run ``examples/<name>`` in-process; return everything it printed.

    Stubs the network (so ``requests.get`` / ``urllib`` never leave the process)
    and neutralises ``time.sleep`` (the examples pace themselves with sleeps that
    are irrelevant to correctness).  Returns the captured stdout.
    """
    import requests
    import urllib.request

    monkeypatch.setattr(requests.Session, "send",
                        lambda self, request, **kw: _FakeResponse(200))
    monkeypatch.setattr(urllib.request.OpenerDirector, "open",
                        lambda self, fullurl, data=None, timeout=None:
                        _FakeResponse(200))
    monkeypatch.setattr(time, "sleep", lambda _seconds: None)

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            runpy.run_path(str(EXAMPLES / name), run_name="__main__")
        except SystemExit:
            pass
    return buf.getvalue()


def _runs_by_name(repo):
    grouped = {}
    for doc in repo.db.runs.find():
        grouped.setdefault(str(doc.get("script_name")), []).append(doc)
    return grouped


# ---------------------------------------------------------------------------
# KI-10 — every HTTP response is counted exactly once (not twice)
# ---------------------------------------------------------------------------

def test_basic_job_counts_each_response_once(client_repo, monkeypatch):
    _run_example(monkeypatch, "basic_job.py")
    runs = _runs_by_name(client_repo)

    extractor = runs["DataExtractor"][0]
    assert extractor["status"] == "SUCCESS"
    assert extractor["requests"] == {"200": 3}   # 3 responses, counted once each
    assert extractor["custom_fields"]["target_domain"] == "api.github.com"

    legacy = runs["LegacyReportGen"][0]
    assert legacy["status"] == "FAILED"
    assert "Database connection dropped" in legacy["error"]


# ---------------------------------------------------------------------------
# KI-12 — multi_stage_job records its steps and prints the parsed host
# ---------------------------------------------------------------------------

def test_multi_stage_records_steps_and_prints_host(client_repo, monkeypatch):
    out = _run_example(monkeypatch, "multi_stage_job.py")
    run = _runs_by_name(client_repo)["script_2"][0]

    assert run["custom_fields"]["step_1"] == "start_process"
    assert run["custom_fields"]["step_2"] == "close"
    assert run["status"] == "unknown"
    assert run["requests"] == {"200": 5}
    # The KI-12 line: URL -> status -> host parsed by w3lib (.hostname, not .host)
    assert "https://www.example.com -> 200 | host: www.example.com" in out


# ---------------------------------------------------------------------------
# B16 — a worker-thread failure ends the run TERMINATED (not clobbered)
# ---------------------------------------------------------------------------

@pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning")
def test_threaded_workers_terminated(client_repo, monkeypatch):
    _run_example(monkeypatch, "threaded_workers.py")
    run = _runs_by_name(client_repo)["threaded_workers_demo"][0]
    assert run["status"] == "TERMINATED"


# ---------------------------------------------------------------------------
# The remaining examples run end-to-end and record what they advertise (KI-14)
# ---------------------------------------------------------------------------

def test_manual_recording_telemetry(client_repo, monkeypatch):
    _run_example(monkeypatch, "manual_recording.py")
    run = _runs_by_name(client_repo)["manual_recording_demo"][0]
    assert run["requests"] == {"200": 2, "404": 1, "500": 1}
    assert run["status"] == "SUCCESS"


def test_failing_job_records_traceback(client_repo, monkeypatch):
    _run_example(monkeypatch, "failing_job.py")
    run = _runs_by_name(client_repo)["failing_job"][0]
    assert run["status"] == "FAILED"
    assert "boom while merging" in run["error"]


def test_status_overrides(client_repo, monkeypatch):
    _run_example(monkeypatch, "status_overrides.py")
    run = _runs_by_name(client_repo)["status_overrides_demo"][0]
    assert run["status"] == "SUCCESS"
    assert run["meta_info"]["env"] == "demo"
    assert run["custom_fields"]["partition"] == "nightly-01"


def test_async_job_completes(client_repo, monkeypatch):
    _run_example(monkeypatch, "async_job.py")
    run = _runs_by_name(client_repo)["async_job_demo"][0]
    assert run["custom_fields"]["completed"] == 4
    assert run["status"] == "SUCCESS"