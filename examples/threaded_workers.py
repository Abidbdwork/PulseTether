"""
Example: worker threads + the threading.excepthook safety net (KI-8 layer 3).

Run:  python examples/threaded_workers.py
Expected: run "threaded_workers_demo" — worker 3 raises inside its thread; the
process-global excepthook marks the run TERMINATED with a reason, and the
main-thread __exit__ must NOT clobber it to FAILED/SUCCESS (B16).
"""
import sys
import threading
import time
from pathlib import Path

# KI-14: make this script work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.pulse_tracker import ScriptTracker


def worker(n: int) -> None:
    time.sleep(0.2 * n)
    if n == 3:
        raise RuntimeError("thread-3 exploded (on purpose)")
    print(f"worker {n} ok")


def run_workers():
    with ScriptTracker("threaded_workers_demo", group="examples") as tracker:
        threads = [threading.Thread(target=worker, args=(n,), name=f"w{n}")
                   for n in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        tracker.set_custom(threads=5, intentional_failures=1)


if __name__ == "__main__":
    run_workers()
    time.sleep(0.3)  # let the excepthook-driven TERMINATED write land first