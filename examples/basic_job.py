import requests
import time
from client.pulse_tracker import ScriptTracker


class DataExtractor:
    @staticmethod
    def run_job():
        # Auto-detects class name: "DataExtractor"
        with ScriptTracker() as tracker:
            tracker.set_custom(**{"target_domain": "api.github.com"})

            for i in range(3):
                res = requests.get("https://api.github.com/events")
                tracker.record_request(res)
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