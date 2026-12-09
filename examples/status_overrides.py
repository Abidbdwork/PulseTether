"""
Example: overriding status / metadata / custom fields mid-run.

Run:  python examples/status_overrides.py
Expected: run "status_overrides_demo" ending in SUCCESS, carrying the
meta_info, custom_fields and patch() updates written below.
"""
import sys
from pathlib import Path

# KI-14: make this script work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.pulse_tracker import ScriptTracker


def nightly_batch():
    with ScriptTracker("status_overrides_demo", group="examples") as tracker:
        tracker.set_meta(env="demo", operator="pulsetether")
        tracker.set_custom(rows_processed=0)

        # Any field can be overwritten at any time:
        tracker.set(status="WARNING", group="examples/nightly")
        tracker.set_custom(rows_processed=42, degraded_source="s3-eu-west-1")

        # patch() works from ANYWHERE — no instance reference needed:
        ScriptTracker.patch(partition="nightly-01")

        # Finish normally; whatever status was set last is what persists.
        tracker.set(status="SUCCESS")


if __name__ == "__main__":
    nightly_batch()
    print("done — inspect 'status_overrides_demo' history on the dashboard")