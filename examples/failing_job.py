"""
Example: a job that fails — the full traceback is captured verbatim.

Run:  python examples/failing_job.py
Expected: run "failing_job" with status FAILED and the RuntimeError traceback
stored in the `error` field (visible on the dashboard detail page).
"""
import sys
from pathlib import Path

# KI-14: make this script work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.pulse_tracker import ScriptTracker


@ScriptTracker(script_name="failing_job", group="examples")
def load_customers():
    """Raises deep inside — the traceback lands in MongoDB, not just stdout."""
    rows = [{"id": i} for i in range(5)]
    raise RuntimeError(f"boom while merging {len(rows)} rows (simulated outage)")


if __name__ == "__main__":
    try:
        load_customers()
    except RuntimeError as exc:
        # The exception propagates out of the decorator (by design), so the
        # caller can still react to it.
        print("caught:", exc)