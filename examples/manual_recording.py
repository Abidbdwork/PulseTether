"""
Example: manual record_request() for HTTP clients the auto-tracking can't see.

Auto-tracking already patches requests.Session.send and
urllib.request.OpenerDirector.open.  record_request() is for everything else
(httpx, custom socket code, mocked clients, ...).

Run:  python examples/manual_recording.py
Expected: run "manual_recording_demo" showing HTTP 200×2, 404×1, 500×1.
"""
import sys
from pathlib import Path

# KI-14: make this script work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.pulse_tracker import ScriptTracker


class _FakeResponse:
    """Minimal stand-in so the demo works without network access."""

    def __init__(self, status_code: int):
        self.status_code = status_code


def collect():
    with ScriptTracker("manual_recording_demo", group="examples") as tracker:
        for code in (200, 200, 404, 500):
            tracker.record_request(_FakeResponse(code))
        tracker.set_custom(note="recorded via the manual record_request() API")


if __name__ == "__main__":
    collect()
    print("done — see 'manual_recording_demo' network telemetry on the dashboard")