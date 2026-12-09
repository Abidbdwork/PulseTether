"""
PulseTether end-to-end demo driver.

Runs every example in examples/ as a subprocess (so each behaves exactly like
`python examples/x.py` from a shell), tolerates network failures, then prints
a summary of everything recorded in the MongoDB `panopticon` database.

Usage:
    python examples/run_all_examples.py             # run all examples
    python examples/run_all_examples.py basic_job   # run a subset by name
    python examples/run_all_examples.py --no-run    # only print the DB summary

Requirements: a reachable MongoDB (default mongodb://localhost:27017, see
server/config.json).  The dashboard (python server/main.py) reads the same DB.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = ROOT / "examples"

DEFAULT_EXAMPLES = [
    "basic_job.py",
    "failing_job.py",
    "status_overrides.py",
    "multi_stage_job.py",
    "threaded_workers.py",
    "manual_recording.py",
    "async_job.py",
]


def run_example(name: str, timeout: int = 180) -> int:
    script = EXAMPLES_DIR / name
    print(f"\n{'=' * 72}\n>  running examples/{name}\n{'=' * 72}", flush=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        proc = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(ROOT),
            env=env,
            timeout=timeout,
        )
        return proc.returncode
    except subprocess.TimeoutExpired:
        print(f"!!  examples/{name} timed out after {timeout}s")
        return -1


def summarize() -> bool:
    """Print the latest run of every script recorded in MongoDB. True on success."""
    server_dir = str(ROOT / "server")
    if server_dir not in sys.path:
        sys.path.insert(0, server_dir)
    try:
        from database import MongoRepository
        repo = MongoRepository()
    except Exception as exc:
        print(f"\nCould not open MongoDB ({exc!r}).")
        print("Start it with:  docker run -d --name pulsetether-mongo -p 27017:27017 mongo:7")
        return False

    print(f"\n{'=' * 72}\nMongoDB summary — {repo.uri} / db '{repo.db_name}'\n{'=' * 72}")
    try:
        latest = repo.get_latest_runs()
    except Exception as exc:
        print(f"Summary query failed: {exc!r}")
        return False

    if not latest:
        print("No runs recorded yet.")
        return True

    hdr = f"{'script':<28}{'run':<5}{'status':<12}{'duration':<10}requests"
    print(hdr)
    print("-" * len(hdr))
    for doc in sorted(latest, key=lambda d: str(d.get("script_name"))):
        print(
            f"{str(doc.get('script_name')):<28}"
            f"{str(doc.get('run_number')):<5}"
            f"{str(doc.get('status')):<12}"
            f"{str(doc.get('duration_sec')):<10}"
            f"{doc.get('requests') or {}}"
        )
    return True


def main(argv) -> int:
    do_run = "--no-run" not in argv
    selected = [a for a in argv if not a.startswith("--")]
    names = selected or DEFAULT_EXAMPLES

    results = {}
    if do_run:
        for name in names:
            if not name.endswith(".py"):
                name += ".py"
            results[name] = run_example(name)
        print(f"\n{'=' * 72}\nExample exit codes:\n{'=' * 72}")
        for name, rc in results.items():
            print(f"  {name:<28} -> exit {rc}")
        print("\nNote: non-zero exits are expected — several examples demo failures "
              "on purpose; their tracebacks are captured in the DB.")

    ok = summarize()
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))