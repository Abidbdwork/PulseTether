# PulseTether

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-blue" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/MongoDB-4.4%2B-47A248" alt="MongoDB">
  <img src="https://img.shields.io/badge/Flask-2.x%20%7C%203.x-red" alt="Flask">
  <img src="https://img.shields.io/badge/WSGI-Waitress-orange" alt="Waitress">
  <img src="https://img.shields.io/badge/UI-Bootstrap%205.3-7952B3" alt="Bootstrap 5.3">
</p>

> **Lightweight, self-hosted execution monitoring for Python scripts.**
> Wrap any script with the bundled `ScriptTracker` client and every run — status, duration, HTTP telemetry, metadata, custom fields, tracebacks, kill signals — is persisted to MongoDB and visualized on a live web dashboard.

> ✅ **Read this first:** every defect originally tracked in this repo (KI-1 … KI-14 and B15 … B22) is **fixed** and covered by a hermetic, CI-runnable test suite. [`BUGS.md`](BUGS.md) is the authoritative register (root cause, fix, and the verifying test for each item); [Known Issues & Workarounds](#known-issues--workarounds) below is a quick status index.

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
  - [1. Start the Dashboard](#1-start-the-dashboard)
  - [2. Instrument Your Scripts](#2-instrument-your-scripts)
  - [3. Run the Examples](#3-run-the-examples)
  - [4. Dashboard & API Endpoints](#4-dashboard--api-endpoints)
- [Data Model](#data-model)
- [Known Issues & Workarounds](#known-issues--workarounds)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Overview

Monitoring ad-hoc Python scripts (ETL jobs, scrapers, batch pipelines, cron tasks) usually means either hand-rolling logging boilerplate in every script or wiring up a full observability platform. PulseTether sits in between:

1. **One import, one `with` block** — instrument a script without changing its logic.
2. **One MongoDB** — a single source of truth for the full run history of every script.
3. **One dashboard** — a Flask web UI that shows the latest status of every tracked script and lets you drill into per-run telemetry and stack traces.

### What is recorded per run

| Field | Description |
|---|---|
| `script_name` / `group` | Script identity and optional grouping label |
| `run_number` | Atomic, auto-incrementing counter per script |
| `status` | `RUNNING` → `SUCCESS` / `FAILED` / `TERMINATED`, or any custom value (`WARNING`, `SKIPPED`, …) |
| `start_time` / `end_time` / `duration_sec` | UTC timing of the run |
| `requests` | HTTP status-code → count map, captured automatically from `requests` and `urllib` calls |
| `meta_info` / `custom_fields` | Free-form key/value data you inject at runtime |
| `error` | Full traceback, captured automatically on failure |
| `termination_reason` | Why the run was killed (signal name / `atexit` / thread exception) |
| `sys_info` | OS, Python version, hostname of the executing machine |

## Features

- 🧩 **Drop-in instrumentation** — context manager, decorator (with or without parentheses), or `ScriptTracker.patch()` callable from any module of your codebase
- 🌐 **Automatic HTTP telemetry** — monkey-patches `requests.Session.send` and `urllib` to count response status codes per run
- 💥 **Crash & termination detection** — captures tracebacks, `SIGINT` / `SIGTERM` / `SIGHUP` / `SIGBREAK` / `SIGABRT`, unhandled worker-thread exceptions, and processes that die while still `RUNNING` (via `atexit`)
- 🔢 **Run numbering** — atomic per-script sequence stored in MongoDB
- 🔁 **Retry-tolerant persistence** — every MongoDB operation retries 3× with linear backoff
- 📊 **Live dashboard** — Bootstrap 5 UI with dark/light theme toggle, auto-refresh, and per-script execution history
- ❤️ **Health probes** — `/health/liveness` and `/health/readiness` endpoints for Kubernetes/Docker
- 🛡️ **Operational hardening** — security headers, per-request IDs, and rotating file logging

## Architecture

```
┌─────────────────────┐          ┌─────────────────────────┐          ┌──────────────────────────┐
│  Your Python script │  writes  │  MongoDB                │  reads   │  Flask dashboard         │
│  + ScriptTracker    │─────────▶│   • runs                │◀─────────│  (server/pulseChecker.py │
│  (client/)          │ (pymongo)│   • counters            │ (pymongo)│   or main.py + Waitress) │
└─────────────────────┘          └─────────────────────────┘          └──────────────────────────┘
      instrumented code                                        Browser UI:  /  and  /script/<name>
```

The client and the server **never talk to each other directly** — MongoDB is the only shared store. Each side creates the indexes it needs on first use. Both sides now default to the **same database** (`panopticon` on `mongodb://localhost:27017`); if you override one side, point the other at the same store (see [Configuration](#configuration) and KI-3).

## Project Structure

```
PulseTether/
├── client/
│   ├── __init__.py
│   └── pulse_tracker.py       # ScriptTracker library — the entire client
├── server/
│   ├── pulseChecker.py        # Flask app: factory, routes, error handlers
│   ├── main.py                # Waitress (production-style) entry point
│   ├── app_ori.py             # Original minimal Flask app (kept for reference)
│   ├── config.py              # Loads config.json into a frozen Config dataclass
│   ├── config.json            # Server configuration (Mongo URI, DB name, host/port)
│   ├── database.py            # MongoRepository — server-side data access
│   ├── req.txt                # Runtime deps (flask, pymongo, waitress, requests, w3lib)
│   └── templates/
│       ├── layout.html        # Base layout: navbar, theme toggle, CDN assets
│       ├── index.html         # Dashboard — latest run per script
│       ├── detail.html        # Per-script history (accordion + pagination)
│       └── error.html         # Error page rendered by the 4xx/5xx branch
├── examples/
│   ├── __init__.py
│   ├── basic_job.py           # Context-manager + decorator demo
│   ├── multi_stage_job.py     # Threaded scraper demo (w3lib host parsing)
│   ├── threaded_workers.py    # Worker-thread failure → TERMINATED demo
│   ├── async_job.py           # asyncio-based tracked job
│   ├── failing_job.py         # FAILED + traceback demo
│   ├── manual_recording.py    # Manual record_request() telemetry demo
│   ├── status_overrides.py    # Custom status / meta / custom_fields demo
│   └── run_all_examples.py    # Runs every example above in sequence
├── tests/
│   ├── conftest.py            # Shared fixtures (mongomock repo injection)
│   ├── test_config.py         # KI-2/3/5/7/11, B17/B19/B20/B21
│   ├── test_routes.py         # KI-4/6/9/13, B18
│   ├── test_templates.py      # KI-9/13
│   ├── test_client_tracker.py # KI-8/10, B15/B16/B21
│   ├── test_examples.py       # KI-10/12/14, B16 (executes every example)
│   ├── test_packaging.py      # KI-1, B22
│   └── test_live.py           # Live MongoDB + HTTP e2e (skipped without Mongo)
├── .gitignore                 # Caches, venv, logs, env files
├── BUGS.md                    # Authoritative bug register (root cause / fix / test)
├── LICENSE                    # MIT license
├── pyproject.toml             # Project metadata
├── pytest.ini                 # Pytest configuration
├── requirements-dev.txt       # req.txt + pytest + mongomock
├── uv.lock
└── README.md
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| Client library | Python 3.9+, `pymongo` |
| Dashboard | Flask, Jinja2, Bootstrap 5.3 + Bootstrap Icons (served via CDN) |
| WSGI server | Waitress (production-style), Flask dev server (fallback) |
| Database | MongoDB 4.4+ (local, Docker, or Atlas) |

## Prerequisites

- **Python 3.9+** — the client uses `contextvars` (3.7+), `threading.excepthook` (3.8+), and PEP 585 builtin generics (`list[...]`, `contextvars.ContextVar[...]`) in module-level annotations, which are evaluated at import and require 3.9+. Developed on Python 3.12 / Windows.
- **MongoDB** — any reachable instance (local, Docker, Atlas).
- **pip** and the `python -m venv` module.

## Installation

### 1. Get the code

```bash
git clone <your-repo-url> PulseTether
cd PulseTether
```

### 2. Create and activate a virtual environment

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> If activation is blocked by the execution policy, run
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and retry.

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

The runtime dependencies are declared in [`server/req.txt`](server/req.txt) (`flask`, `pymongo`, `waitress`, `requests`, `w3lib`) and are now complete (KI-1):

```bash
pip install -r server/req.txt
```

To also run the test suite, install the development extras (pulls in `req.txt` plus `pytest` and `mongomock`):

```bash
pip install -r requirements-dev.txt
```

Notes:
- `jinja2` is pulled in automatically by Flask.
- `w3lib` is used by `examples/multi_stage_job.py` to parse the request host (KI-12).

### 4. Start MongoDB

Any of these works — just note the connection string, you need it for configuration:

```bash
# Option A: local MongoDB service already running on the default port
#   → mongodb://localhost:27017

# Option B: quick MongoDB via Docker
docker run -d --name pulsetether-mongo -p 27017:27017 mongo:7

# Option C: MongoDB Atlas — copy your connection string, e.g.
#   mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net
```

---

## Configuration

PulseTether has **two independent configuration surfaces**:

- the **client** reads environment variables (`MONGO_URI`, `DB_NAME`, …)
- the **server** reads `server/config.json` (plus a few env vars)

They should point to the **same MongoDB database** — both now default to `panopticon` on `mongodb://localhost:27017`, so they agree out of the box (KI-3); override both together if you change one.

### Client configuration (environment variables)

Set these in the environment of every process that runs tracked scripts:

| Variable | Default | Effect |
|---|---|---|
| `MONGO_URI` | `""` → falls back to `mongodb://localhost:27017` | MongoDB connection string |
| `DB_NAME` | `panopticon` | Database that runs are written to |
| `AUTO_REFRESH_SEC` | `3` | *(loaded but currently unused — legacy)* |
| `ALERT_WEBHOOK` | `""` | *(loaded but currently unused — legacy)* |

**Windows (PowerShell) — current session:**
```powershell
$env:MONGO_URI = "mongodb://localhost:27017"
$env:DB_NAME   = "panopticon"
```

**Windows — persistent (affects new shells only):**
```powershell
setx MONGO_URI "mongodb://localhost:27017"
setx DB_NAME "panopticon"
```

**macOS / Linux:**
```bash
export MONGO_URI="mongodb://localhost:27017"
export DB_NAME="panopticon"
```

### Server configuration (`server/config.json`)

Shipped contents — **point `mongo_uri` / `db_name` (and `dashboard_host` / `dashboard_port`) at your environment:**

```json
{
  "mongo_uri": "mongodb://localhost:27017",
  "db_name": "panopticon",
  "dashboard_host": "0.0.0.0",
  "dashboard_port": 8888,
  "alert_webhook": "https://hooks.slack.com/services/your/webhook",
  "auto_refresh_sec": 3
}
```

| Key | Actually used? | Notes |
|---|---|---|
| `mongo_uri` | ✅ | Connection string used by the dashboard's `MongoRepository` |
| `db_name` | ✅ | Database the dashboard reads from |
| `dashboard_host` / `dashboard_port` | ✅ | Host/port both entry points bind (KI-11) — default `0.0.0.0:8888` |
| `alert_webhook` | ❌ | Loaded into `Config` but unused (reserved) |
| `auto_refresh_sec` | ✅ | Default dashboard auto-refresh interval; the `AUTO_REFRESH_INTERVAL` env var overrides it (B20) |

> 🔒 **Security note:** the shipped `config.json` carries no credentials (they were removed under KI-3/KI-13). Add your own for a real deployment; the repo's `.gitignore` already excludes logs, caches, virtual envs, and `.env` files.

### Server environment variables (optional)

| Variable | Default | Actually used? |
|---|---|---|
| `FLASK_SECRET_KEY` | random per process | ✅ |
| `AUTO_REFRESH_INTERVAL` | `config.json`'s `auto_refresh_sec` (3) | ✅ Overrides the dashboard auto-refresh interval, in seconds (B20) |
| `MAX_PAGE_SIZE` | `50` | ✅ Upper bound for `per_page` on history pages |
| `LOG_LEVEL` | `INFO` | ✅ |
| `MONGO_URI` / `DB_NAME` | `config.json` value | ✅ Overrides the DB connection (KI-5). Precedence: **env > `config.json` > hard default** |

### Pointing client and server at the same data

Example — local MongoDB, single database named `panopticon`:

1. **Client side:** `export DB_NAME=panopticon` (plus `MONGO_URI` if not localhost)
2. **Server side:** edit `server/config.json`:
   ```json
   { "mongo_uri": "mongodb://localhost:27017", "db_name": "panopticon" }
   ```

---

## Usage

### 1. Start the Dashboard

> ✅ The server can be started from **any directory** (KI-2): `config.py` resolves `config.json` module-relative, and the `CONFIG_PATH` env var overrides the location if you ever need to.

**Development (Flask dev server):**
```bash
python server/pulseChecker.py
```

**Production-style (Waitress):**
```bash
python server/main.py
```

Both bind the host/port from `config.json` (`dashboard_host` / `dashboard_port`, default **`0.0.0.0:8888`** — KI-11), so open **http://localhost:8888**.

Good to know:
- `main.py` imports the module-level `app` from `pulseChecker`, so the Flask app is created **exactly once** (KI-7) and the log handler is attached idempotently — log lines are no longer duplicated.
- The server writes a rotating log to `server/app.log` (**module-relative**, B17; 10 MB × 3 backups), regardless of the directory you launch from.

### 2. Instrument Your Scripts

The tracker lives in `client/pulse_tracker.py`. From the **project root** (or with the root on `PYTHONPATH`), import it as:

```python
from client.pulse_tracker import ScriptTracker
```

#### Pattern A — context manager (recommended)

```python
from client.pulse_tracker import ScriptTracker
import time

with ScriptTracker("nightly_etl", group="batch") as tracker:
    tracker.set_meta(env="prod", version="2.1")
    tracker.set_custom(rows_processed=500, source="s3")

    time.sleep(1)

    # Any field can be overwritten mid-run; changes hit MongoDB immediately:
    tracker.set(status="WARNING")
```

Omit the name and it is auto-detected from the enclosing class, function, or script file:

```python
class DataExtractor:
    def run_job(self):
        with ScriptTracker() as tracker:   # tracked as "DataExtractor"
            ...
```

#### Pattern B — decorator with name/group

```python
from client.pulse_tracker import ScriptTracker

@ScriptTracker("LegacyReportGen", group="reports")
def generate_reports():
    raise ValueError("Demo failure — captured as FAILED with full traceback")
```

#### Pattern C — bare decorator (no parentheses)

```python
from client.pulse_tracker import ScriptTracker

@ScriptTracker
def my_job():
    ...
```

> Patterns B & C build a **new tracker per call**, but KI-8 is fixed: `atexit` / `threading.excepthook` / signal handlers are now installed **once process-wide** and dispatch to every live tracker, so handlers no longer accumulate. Pattern A with a reused instance is still the tidiest choice for long-lived processes.

#### Pattern D — `patch()` from anywhere (no instance plumbing)

While a tracked run is active, any module can update it through a `contextvars`-based handle:

```python
from client.pulse_tracker import ScriptTracker

def helper():
    ScriptTracker.patch(status="WARNING", rows_done=100)  # known top-level fields
    ScriptTracker.patch(env="prod")                       # unknown keys → custom_fields

def main():
    with ScriptTracker("my_job"):
        helper()
```

#### Tracker API at a glance

| Call | Effect |
|---|---|
| `tracker.set(**fields)` | Overwrite top-level fields (`status`, `group`, `script_name`, …); pass `meta_info={...}` / `custom_fields={...}` for nested dicts |
| `tracker.set_meta(**kv)` | Merge keys into `meta_info` |
| `tracker.set_custom(**kv)` | Merge keys into `custom_fields` |
| `ScriptTracker.patch(**kv)` | Context-aware `set()` / `set_custom()` — callable from anywhere during a run |
| `tracker.record_request(response)` | Manually count an HTTP response (usually unnecessary — auto-tracking handles it) |
| `ScriptTracker.get_active()` | Return the currently active tracker instance, or `None` |

**Status lifecycle:** a run starts as `RUNNING` and ends as `SUCCESS` (clean exit), `FAILED` (exception — full traceback stored), `TERMINATED` (signal or process exit while running), or stays at whatever you set via `set(status=...)` (e.g. `WARNING`, `SKIPPED`).

**HTTP auto-tracking:** during an active run, `requests` (`Session.send`) and `urllib` (`OpenerDirector.open`) are monkey-patched so response status codes are counted per run. Each response is counted **exactly once** — the patched `Session.send` is the single source of truth (KI-10); call `record_request()` manually only for responses the patch cannot see.

### 3. Run the Examples

> ✅ Each example bootstraps its own `sys.path` from `__file__`, so it is cwd-independent (KI-14) and plain invocation works from anywhere:

```bash
python examples/basic_job.py
python examples/multi_stage_job.py     # requires: pip install w3lib
```

Run the whole set at once — each as a subprocess, then a summary of everything recorded in MongoDB:

```bash
python examples/run_all_examples.py            # all examples
python examples/run_all_examples.py basic_job  # a subset, by name
python examples/run_all_examples.py --no-run   # only print the DB summary
```

What each example demonstrates (all are executed and asserted by `tests/test_examples.py`):

- **`basic_job.py`** — class-based auto name detection (`DataExtractor`), a decorator-supplied script name (`LegacyReportGen`), failure traceback capture (`FAILED` + populated `error` field), and 3 HTTP responses counted **exactly once** each (KI-10).
- **`multi_stage_job.py`** — a `ThreadPoolExecutor` fan-out over 5 URLs under one tracked run (`script_2`), staged `custom_fields` (`step_1`/`step_2`), a custom final status, and per-URL `URL -> <status> | host: <parsed host>` output via `w3lib` (KI-12).
- **`threaded_workers.py`** — worker threads where one raises; the process-global `threading.excepthook` marks the run `TERMINATED` and the main-thread `__exit__` must not clobber it (B16).
- **`async_job.py`** — an `asyncio` workload wrapped in a single tracking context (`async_job_demo`, `runtime=asyncio`, `completed=4`).
- **`failing_job.py`** — a job that raises deep inside; the full `RuntimeError` traceback is captured verbatim into the `error` field (`failing_job` → `FAILED`).
- **`manual_recording.py`** — manual `record_request()` telemetry for clients the auto-patch cannot see (`manual_recording_demo`, HTTP 200×2 / 404×1 / 500×1).
- **`status_overrides.py`** — overriding status / `meta_info` / `custom_fields` mid-run, including `ScriptTracker.patch()` from anywhere; ends in `SUCCESS`.
- **`run_all_examples.py`** — the end-to-end driver: runs every example above as a subprocess, tolerates network failures, then prints a summary of everything recorded in MongoDB.

### 4. Dashboard & API Endpoints

| Route | Method | Description |
|---|---|---|
| `/` | GET | Dashboard — latest run per script with status badges, HTTP telemetry, and auto-refresh |
| `/script/<script_name>` | GET | Full run history for one script (accordion: telemetry, custom fields, traceback). Query params: `?page=N&per_page=M`, where `M` ≤ `MAX_PAGE_SIZE` (default 50; per-page default 20) |
| `/health/liveness` | GET | Always `200 {"status": "ok"}` |
| `/health/readiness` | GET | `200` when MongoDB answers a ping, otherwise `503 {"status": "not_ready", "reason": "database_unreachable"}` |

Notes:
- `per_page` is clamped into `[1, MAX_PAGE_SIZE]`, so `?per_page=0` or a negative value no longer raises `ZeroDivisionError` (KI-6).
- History pages render pagination controls (prev / next + numbered links) from the computed `page` / `pages` / `total` (KI-9).
- The dashboard's own failure path renders `server/templates/error.html`, which now exists (KI-4); API/health routes still return JSON for 4xx/5xx.

---

## Data Model

Everything lives in the database selected by `DB_NAME` (client) / `db_name` (server `config.json`). Two collections are used:

### `runs` — one document per execution

```json
{
  "_id": "ObjectId('...')",
  "script_name": "nightly_etl",
  "group": "batch",
  "run_number": 3,
  "status": "SUCCESS",
  "start_time": "ISODate('2026-12-09T10:00:00Z')",
  "end_time": "ISODate('2026-12-09T10:00:12Z')",
  "duration_sec": 12.3456,
  "error": "Traceback (most recent call last): ...",
  "termination_reason": "Signal received: SIGINT",
  "sys_info": {
    "os": "Windows",
    "python_version": "3.12.12",
    "node": "MY-HOSTNAME"
  },
  "requests": { "200": 5, "404": 1 },
  "meta_info": { "env": "prod", "version": "2.1" },
  "custom_fields": { "rows_processed": 500, "source": "s3" }
}
```

- `error` is present only on `FAILED` runs; `termination_reason` only on `TERMINATED` runs.
- Indexes are created automatically (by the client on first use): `(script_name, start_time DESC)`, `(status)`, `(group)`.

### `counters` — atomic run numbering

```json
{ "_id": "nightly_etl", "seq": 3 }
```

One document per script, incremented with `$inc` + `upsert` every time a run starts.

---

## Known Issues & Workarounds

> ✅ **All defects are now fixed** — no workarounds remain. This table is a compact *status index*; the authoritative root-cause / fix / verifying-test detail for each item is in [`BUGS.md`](BUGS.md). Severity legend (as in `BUGS.md`): 🔴 Critical · 🟠 Major · 🟡 Minor · ⚪ Trivial.

| ID | Sev. | One-line fix | Status |
|----|------|--------------|--------|
| KI-1 | 🔴 | `server/req.txt` completed (`flask`, `pymongo`, `waitress`, `requests`, `w3lib`); `requirements-dev.txt` added | ✅ Fixed |
| KI-2 | 🟠 | `config.py` resolves `config.json` module-relative (+ `CONFIG_PATH` override) | ✅ Fixed |
| KI-3 | 🔴 | client & server both default to `panopticon` on `mongodb://localhost:27017`; credentials removed | ✅ Fixed |
| KI-4 | 🟠 | `server/templates/error.html` added | ✅ Fixed |
| KI-5 | 🟠 | `MONGO_URI` / `DB_NAME` env vars honoured (env > `config.json` > default); 5 s server-selection timeout | ✅ Fixed |
| KI-6 | 🟠 | `per_page` clamped into `[1, MAX_PAGE_SIZE]` | ✅ Fixed |
| KI-7 | 🟡 | `main.py` imports the module-level `app`; the log handler is attached once | ✅ Fixed |
| KI-8 | 🟠 | `atexit` / signal / `threading.excepthook` installed once process-wide, dispatched to live trackers | ✅ Fixed |
| KI-9 | 🟡 | `detail.html` renders the computed pagination controls | ✅ Fixed |
| KI-10 | 🟠 | the patched `Session.send` counts each response once (manual double-count removed) | ✅ Fixed |
| KI-11 | 🟡 | both entry points bind `CONFIG.DASHBOARD_HOST` / `DASHBOARD_PORT` (`8888`); no hardcoded ports | ✅ Fixed |
| KI-12 | 🟡 | `multi_stage_job.py` prints the URL, status, and parsed host via `w3lib` (`featurs` typo fixed) | ✅ Fixed |
| KI-13 | 🟡 | cosmetic cluster fixed (`Running...`, no bogus `Z`, docstring header, `return None`, unused repo methods, credentials) | ✅ Fixed |
| KI-14 | 🟠 | every example bootstraps `sys.path` from `__file__` (cwd-independent) | ✅ Fixed |

The later-round defects **B15–B22** (lazy client repository, `TERMINATED` preserved through `__exit__`, module-relative `server/app.log`, detail-page auto-refresh, server-side index setup, a single refresh knob, `ReturnDocument.AFTER`, and repo hygiene) are tracked in [`BUGS.md`](BUGS.md) as well — **all ✅ Fixed** (B22 now includes an MIT `LICENSE`).

---

## Troubleshooting

**Dashboard shows "No telemetry data captured yet"**
1. Confirm a tracked script actually ran — check the `runs` collection in MongoDB.
2. Client and server now default to the **same** database (`panopticon` on `mongodb://localhost:27017`), so they agree out of the box (KI-3); if you overrode one side, point both at the same `mongo_uri` **and** `db_name`.
3. Confirm MongoDB is reachable from both processes.

**`FileNotFoundError: Config missing at config.json`**
→ Should not occur — `config.json` is resolved module-relative, so the server starts from any directory (KI-2). If you relocated it, point `CONFIG_PATH` at the new location.

**`ModuleNotFoundError: No module named 'client'`**
→ The bundled examples now bootstrap `sys.path` from `__file__`, so `python examples/<name>.py` works from any cwd (KI-14). In your *own* script, add the project root to `sys.path` (or run it as a module from the root).

**`ModuleNotFoundError: No module named 'flask'` (or `pymongo`, `waitress`, `requests`)**
→ Install the declared runtime set: `pip install -r server/req.txt` (KI-1). For the test suite: `pip install -r requirements-dev.txt`.

**`ModuleNotFoundError: No module named 'pymongo'`**
→ Install `pymongo` wherever tracked scripts run (`pip install -r server/req.txt`). Note the client now resolves its repository **lazily** (B15), so importing the tracker no longer hangs ~18 s waiting for a MongoDB that isn't there — but the package is still required to record runs.

**Dashboard failure page, or `TemplateNotFound: error.html`**
→ `error.html` now exists (KI-4), so a dashboard DB-fetch failure renders the error page instead of crashing with a second `TemplateNotFound`. Check MongoDB connectivity and `server/config.json`.

**500 on `/script/<name>?per_page=0`**
→ No longer — `per_page` is clamped into `[1, MAX_PAGE_SIZE]` (KI-6).

**Server hangs for ~30 s on startup, then fails**
→ The server now uses a 5 s server-selection timeout (KI-5), so an unreachable MongoDB fails fast. Verify `mongo_uri` (host, port, credentials) in `server/config.json` and that MongoDB is running.

**Every log line appears twice in `app.log`**
→ Should not occur — `main.py` imports the single module-level `app` and the rotating handler is attached once (KI-7 / B17). If you see duplicates, check you haven't started two server processes.

**A run is stuck at `RUNNING` after Ctrl+C / `kill`**
→ Ctrl+C now leaves the run `TERMINATED` (the signal handler's status is no longer clobbered by `__exit__` — B16). Only `SIGKILL` (`kill -9`) or `os._exit()` bypasses this — patch the document's `status` in MongoDB manually if needed.

**`setx` env vars don't take effect in the current terminal**
→ `setx` affects *future* shells only; restart the terminal or set `$env:DB_NAME` for the current session.

---

## License

Released under the **MIT License** — see [`LICENSE`](LICENSE).

© 2026 PulseTether contributors.