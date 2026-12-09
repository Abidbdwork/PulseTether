"""
Example: asyncio workload wrapped in a tracking context.

The tracker is a plain (synchronous) context manager — that's fine: it wraps
the whole coroutine tree, and ScriptTracker.patch() works from any task.

Run:  python examples/async_job.py
Expected: run "async_job_demo" with custom fields runtime=asyncio, completed=4.
"""
import asyncio
import sys
from pathlib import Path

# KI-14: make this script work from ANY working directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from client.pulse_tracker import ScriptTracker


async def fetch(task_name: str, delay: float) -> str:
    await asyncio.sleep(delay)
    return task_name


async def main():
    with ScriptTracker("async_job_demo", group="examples") as tracker:
        tracker.set_custom(runtime="asyncio")
        results = await asyncio.gather(
            *(fetch(f"task-{i}", 0.05 * i) for i in range(4))
        )
        tracker.set_custom(completed=len(results))


if __name__ == "__main__":
    asyncio.run(main())