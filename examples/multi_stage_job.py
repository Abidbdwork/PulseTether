"""
Example: multi-stage job with a ThreadPoolExecutor fan-out over 5 URLs.

Run:  python examples/multi_stage_job.py
Expected: run "script_2" carrying custom fields step_1/step_2 and final status
"unknown" (set explicitly by the example).  Tolerates network failures.
"""
import sys
from pathlib import Path

# KI-14: make `python examples/multi_stage_job.py` work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import requests
from w3lib import url as w3url          # KI-12: w3lib is now actually used
from concurrent.futures import ThreadPoolExecutor

from client.pulse_tracker import ScriptTracker


# @ScriptTracker(script_name="test_2")
class test_scraper:
    def __init__(self, Tracker: ScriptTracker):
        self.urls = ["https://www.example.com", "https://www.example.org", "https://www.example.de",
                     "https://www.example.tk", "https://www.example.co"]
        self.tracker = Tracker
        self.start_process()
        self.close()

    def start_process(self):
        self.tracker.set_custom(**{"step_1": "start_process"})

        with ThreadPoolExecutor(max_workers=len(self.urls)) as worker:
            # KI-12: was misspelled `featurs` — and the results were never
            # awaited, so worker errors vanished silently.
            futures = [worker.submit(self.request_sender, i) for i in self.urls]
            for future in futures:
                future.result()

    @staticmethod
    def request_sender(Url):
        try:
            res = requests.get(Url)
            # KI-12: was `print(url, res)` — printed the w3lib MODULE object
            # and the raw Response repr.  Now: URL -> status -> parsed host.
            print(Url, "->", res.status_code, "| host:", w3url.parse_url(Url).hostname)
            return res
        except Exception as e:
            print(Url, "->", "ERROR:", e)

    def close(self):
        self.tracker.set_custom(**{"step_2": "close"})
        self.tracker.status = "unknown"


if __name__ == '__main__':
    with ScriptTracker(script_name="script_2") as tracker:
        test_scraper(tracker)
