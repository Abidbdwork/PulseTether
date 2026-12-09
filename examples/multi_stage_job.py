import requests
from w3lib import url

from client.pulse_tracker import ScriptTracker
from concurrent.futures import ThreadPoolExecutor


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
            featurs = [worker.submit(self.request_sender, i) for i in self.urls]

    @staticmethod
    def request_sender(Url):
        try:
            res = requests.get(Url)
            print(url, res)
            return res
        except Exception as e:
            print(url, e)

    def close(self):
        self.tracker.set_custom(**{"step_2": "close"})
        self.tracker.status = "unknown"


if __name__ == '__main__':
    with ScriptTracker(script_name="script_2") as tracker:
        test_scraper(tracker)
