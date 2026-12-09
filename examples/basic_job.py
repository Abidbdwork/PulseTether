"""
Example: plain HTTP calls, class-based auto-detection, and a failing job.

Run:  python examples/basic_job.py
Expected: two runs land in the `panopticon` DB —
  * "DataExtractor"   -> SUCCESS (3 recorded HTTP requests, counted ONCE each)
  * "LegacyReportGen" -> FAILED  (full traceback captured in the `error` field)
"""
import sys
import time
from pathlib import Path

# KI-14: make `python examples/basic_job.py` work from ANY working directory
# by putting the project root on sys.path before importing `client`.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests
from client.pulse_tracker import ScriptTracker


class DataExtractor:
    # Instance method (not @staticmethod) so _detect_name() sees `self` and
    # auto-detects the class name "DataExtractor" as documented.
    def run_job(self):
        # Auto-detects class name: "DataExtractor"
        with ScriptTracker() as tracker:
            tracker.set_custom(**{"target_domain": "api.github.com"})

            for i in range(3):
                # KI-10: requests.Session.send is auto-patched by the tracker,
                # so the manual record_request() that used to live here made
                # every response count TWICE.  One call -> one count.
                requests.get("https://api.github.com/events")
                time.sleep(1)


@ScriptTracker(script_name="LegacyReportGen")
def generate_reports():
    """Manual script name override via decorator."""
    time.sleep(2)
    # Simulating a failure to demonstrate traceback capturing
    raise ValueError("Database connection dropped unexpectedly.")


if __name__ == "__main__":
    extractor = DataExtractor()
    extractor.run_job()

    try:
        generate_reports()
    except Exception as e:
        print(e)
        pass