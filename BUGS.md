# PulseTether — Bug Tracker

> Every known bug in this repository, with severity, root cause, fix, and the
> unit test that verifies it. Companion document to [`README.md`](README.md)
> (its *Known Issues & Workarounds* section mirrors this tracker).
>
> **Last updated:** 2026-12-09 · **Maintainer:** manual (update alongside code changes)

## Severity levels

| Level | Meaning |
|---|---|
| 🔴 **Critical** | Core functionality broken; fresh setup fails or dashboard shows nothing |
| 🟠 **Major** | Feature degraded, or telemetry/data is silently wrong |
| 🟡 **Minor** | Inconsistency, annoyance, dead configuration |
| ⚪ **Trivial** | Cosmetic / repository hygiene |

**Status values:** `Open` · `🟡 Partial` · `✅ Fixed` · `📝 Documented (no code change)`

## Summary

| ID | Sev | Component | Title | Status | Verifying test |
|----|-----|-----------|-------|--------|----------------|
| KI-1  | 🔴 | `server/req.txt` | Runtime deps missing (flask, requests); dead deps listed (fastapi, psutil, python-multipart) | ✅ Fixed | `tests/test_packaging.py` |
| KI-2  | 🟠 | `server/config.py` | `config.json` loaded CWD-relative → server crashes outside `server/` | ✅ Fixed | `tests/test_config.py` |
| KI-3  | 🔴 | client ↔ server | Three different default DB names (`panopticon` / `build_monitoring` / `scripts_db`) → dashboard empty | ✅ Fixed | `tests/test_config.py` |
| KI-4  | 🟠 | `server/templates/` | `error.html` missing → the 500 branch crashes with `TemplateNotFound` | ✅ Fixed | `tests/test_routes.py` |
| KI-5  | 🟠 | `server/pulseChecker.py`, `database.py` | `MONGO_URI` / `DB_NAME` env vars computed but never used by the repository | ✅ Fixed | `tests/test_config.py` |
| KI-6  | 🟠 | `server/pulseChecker.py` | `?per_page=0` → `ZeroDivisionError`; negative `per_page` misbehaves | ✅ Fixed | `tests/test_routes.py` |
| KI-7  | 🟡 | `server/pulseChecker.py`, `main.py` | Flask app created twice per production start (module-level + `main.py`) | ✅ Fixed | `tests/test_config.py` |
| KI-8  | 🟠 | `client/pulse_tracker.py` | atexit / `threading.excepthook` / signal handlers accumulate per tracker instance | ✅ Fixed | `tests/test_client_tracker.py` |
| KI-9  | 🟡 | `server/templates/detail.html` | Pagination computed server-side but never rendered — no way to page through history | ✅ Fixed | `tests/test_routes.py` |
| KI-10 | 🟠 | `examples/basic_job.py` | Every HTTP request counted twice (auto-tracking **plus** manual `record_request`) | ✅ Fixed | `tests/test_examples.py` |
| KI-11 | 🟡 | `server/config.json`, `main.py` | `dashboard_host` / `dashboard_port` ignored; ports hardcoded (58220 / 5000) | ✅ Fixed | `tests/test_config.py` |
| KI-12 | 🟡 | `examples/multi_stage_job.py` | Prints the w3lib *module* instead of the request URL; `featurs` typo; w3lib effectively unused | ✅ Fixed | `tests/test_examples.py` |
| KI-13 | 🟡 | various | Cosmetic cluster: `Running...s`, bogus `Z` timestamp suffix, stale docstring header, unreachable `return None`, unused server repo methods, committed credentials | ✅ Fixed | `tests/test_templates.py` |
| KI-14 | 🟠 | `examples/` | `python examples/x.py` → `ModuleNotFoundError: No module named 'client'` (sys.path) | ✅ Fixed | `tests/test_examples.py` |
| B15   | 🟠 | `client/pulse_tracker.py` | MongoDB required **at import time** (eager `_repo` class attribute); import hangs ~18 s then dies | ✅ Fixed | `tests/test_client_tracker.py` |
| B16   | 🟡 | `client/pulse_tracker.py` | Ctrl+C: `__exit__` overwrites the signal-marked `TERMINATED` status with `FAILED` | ✅ Fixed | `tests/test_client_tracker.py` |
| B17   | 🟡 | `server/pulseChecker.py` | `app.log` written CWD-relative; location varies with launch dir; untracked by git | ✅ Fixed | `tests/test_config.py` |
| B18   | 🟡 | `server/templates/detail.html` | Detail page never auto-refreshes (`refresh` only passed to `index.html`) | ✅ Fixed | `tests/test_routes.py` |
| B19   | 🟡 | `server/database.py` | `_setup_indexes()` never called on the server side | ✅ Fixed | `tests/test_config.py` |
| B20   | 🟡 | config plumbing | Split refresh knobs (`AUTO_REFRESH_SEC` vs `AUTO_REFRESH_INTERVAL`); client `AUTO_REFRESH`/`WEBHOOK` fields dead | ✅ Fixed | `tests/test_config.py` |
| B21   | 🟡 | client + `server/database.py` | `return_document=True` (deprecated style) instead of `ReturnDocument.AFTER` | ✅ Fixed | `tests/test_config.py` |
| B22   | ⚪ | repo hygiene | No `.gitignore`, no tests, no LICENSE file | ✅ Fixed | `tests/test_packaging.py` |

## Bug details

### KI-1 · 🔴 · `server/req.txt` — incomplete dependency list
- **Root cause:** The file listed `fastapi`, `psutil`, `python-multipart` and `jinja2` — none of which are imported anywhere — and omitted the packages the code *does* import: `flask`, `requests`, `w3lib`.
- **Repro:** `pip install -r server/req.txt` then `python server/pulseChecker.py` → `ModuleNotFoundError: No module named 'flask'`.
- **Impact:** A fresh checkout could not start the dashboard at all.
- **Fix:** `server/req.txt` rewritten with the real runtime set (`flask>=3.0`, `pymongo>=4.6`, `waitress>=3.0`, `requests>=2.31`, `w3lib>=2.1`); new `requirements-dev.txt` pulls in `req.txt` plus `pytest` and `mongomock` for hermetic tests.
- **Test:** `tests/test_packaging.py`.
- **Status:** ✅ Fixed

### KI-2 · 🟠 · `server/config.py` — CWD-relative config load
- **Root cause:** `load_config(path="config.json")` resolved against the *current working directory*, and `CONFIG = load_config()` ran at import time.
- **Repro:** From the repo root: `python server/main.py` → `FileNotFoundError: Config missing at config.json`.
- **Impact:** The server only started when launched from inside `server/`.
- **Fix:** Default path is now module-relative (`Path(__file__).parent / "config.json"`); `CONFIG_PATH` env var overrides the location; explicit `path` argument still supported.
- **Test:** `tests/test_config.py::test_load_config_from_any_cwd`, `::test_config_path_env_override`.
- **Status:** ✅ Fixed

### KI-3 · 🔴 · Three different default database names (client ↔ server mismatch)
- **Root cause:** Client `_Config` defaulted to `panopticon`; `config.py` fallback said `build_monitoring`; shipped `config.json` said `build_monitoring`; `pulseChecker.py` env-var fallback said `scripts_db`. The client wrote to a DB the dashboard never read.
- **Repro:** Run `python examples/basic_job.py`, open the dashboard → "No runs yet".
- **Fix:** Canonical DB name is now **`panopticon`** everywhere (client unchanged; `config.py` fallback → `panopticon`; `config.json` → `panopticon`; `pulseChecker.py` env fallback → `CONFIG.DB_NAME`). Original shipped values (`mongodb://ad:mlWp@0.0.0.0:8000` / `build_monitoring`) were replaced with `mongodb://localhost:27017` per maintainer decision — credentials no longer live in the repo.
- **Test:** `tests/test_config.py::test_db_name_alignment`.
- **Status:** ✅ Fixed

### KI-4 · 🟠 · `server/templates/error.html` missing
- **Root cause:** The `HTTPException` handler renders `error.html`, but the file did not exist.
- **Impact:** Every 4xx/5xx produced a *second* failure (`TemplateNotFound`) instead of a friendly page.
- **Fix:** Created `server/templates/error.html` (extends `layout.html`; renders the `error=` message the dashboard's 500 branch passes, plus a link back to the dashboard).
- **Test:** `tests/test_routes.py::test_error_page_renders`.
- **Status:** ✅ Fixed

### KI-5 · 🟠 · `MONGO_URI` / `DB_NAME` env vars computed but never used
- **Root cause:** `create_app()` built `MONGO_URI`/`DB_NAME` from environment variables, then called `MongoRepository()` which read `CONFIG` directly — the intended wiring was commented out.
- **Fix:** `MongoRepository(config=None, uri=None, db_name=None)`; `create_app()` now passes `uri=app.config["MONGO_URI"], db_name=app.config["DB_NAME"]`. Precedence: env > `config.json` > hard default. Added `serverSelectionTimeoutMS=5000` for fast failure when Mongo is down.
- **Test:** `tests/test_config.py::test_env_overrides_config_file`.
- **Status:** ✅ Fixed

### KI-6 · 🟠 · `?per_page=0` → `ZeroDivisionError`
- **Root cause:** `per_page` was only clamped from above (`min(..., MAX_PAGE_SIZE)`); `pages = (total + per_page - 1) // per_page` then divides by zero. Negative values produced nonsensical pagination.
- **Fix:** `per_page = max(1, min(request.args.get("per_page", 20, type=int), MAX_PAGE_SIZE))` in the detail route.
- **Test:** `tests/test_routes.py::test_per_page_clamping` (parametrized: `0`, `-5`, `10**6`, `abc`).
- **Status:** ✅ Fixed

### KI-7 · 🟡 · Flask app created twice per production start
- **Root cause:** `pulseChecker.py` had a module-level `app = create_app()` **and** `main.py` called `create_app()` again → two apps, two Mongo clients, two log handlers, two index-creation passes.
- **Fix:** `main.py` now imports the module-level `app` from `pulseChecker`; the RotatingFileHandler attachment in `create_app()` is idempotent (guards on handler path).
- **Test:** `tests/test_config.py::test_single_app_and_handler`.
- **Status:** ✅ Fixed

### KI-8 · 🟠 · Client hook accumulation (atexit / excepthook / signals)
- **Root cause:** Every `ScriptTracker()` registered its own `atexit` callback, wrapped `threading.excepthook` (nesting one layer deeper each time) and re-installed signal handlers. Scripts creating trackers in a loop grew state unboundedly; a single unhandled thread error was reported N times by N nested wrappers.
- **Fix:** Process-global one-shot installation: `_install_process_hooks()` guard plus a `_LIVE_TRACKERS` registry; the global `atexit` / `threading.excepthook` / signal handlers dispatch to every currently live tracker exactly once.
- **Test:** `tests/test_client_tracker.py::test_excepthook_installed_once`, `::test_live_tracker_registry`.
- **Status:** ✅ Fixed

### KI-9 · 🟡 · `server/templates/detail.html` — pagination never rendered
- **Root cause:** the `/script/<name>` route computed `total_pages` / `page_links`, but `detail.html` had no pagination block, so runs beyond the first page were unreachable from the UI.
- **Fix:** `detail.html` renders the computed pagination (prev / next + numbered links); the route supplies the pagination context to the template.
- **Test:** `tests/test_routes.py::test_detail_pagination_links`, `tests/test_templates.py::test_pagination_block_present`.
- **Status:** ✅ Fixed

### KI-10 · 🟠 · `examples/basic_job.py` — every HTTP response counted twice
- **Root cause:** the example relied on the tracker's auto-patched `Session.send` (KI-8) *and* also called `tracker.record_request()` manually, so each response incremented `requests` twice.
- **Fix:** removed the manual `record_request()` calls; the patched `Session.send` is the single source of truth ("one call → one count").
- **Test:** `tests/test_examples.py::test_basic_job_counts_each_response_once` (asserts `{"200": 3}`), `tests/test_client_tracker.py::test_auto_track_counts_once`.
- **Status:** ✅ Fixed

### KI-11 · 🟡 · `server/config.json`, `main.py` — dashboard host/port ignored
- **Root cause:** `main.py` / `pulseChecker.py` hardcoded `port=58220` / `port=5000` and ignored the `dashboard_host` / `dashboard_port` keys loaded from `config.json`.
- **Fix:** both entry points bind `CONFIG.DASHBOARD_HOST` / `CONFIG.DASHBOARD_PORT`; no hardcoded ports remain.
- **Test:** `tests/test_config.py::test_dashboard_host_port_wired`.
- **Status:** ✅ Fixed

### KI-12 · 🟡 · `examples/multi_stage_job.py` — printed the w3lib module, not the URL
- **Root cause:** the example printed the `w3lib.url` *module* repr instead of the request URL / parsed host, carried a `featurs` typo, and left `w3lib` effectively unused. (`w3lib.url.parse_url()` returns a `urllib.parse.ParseResult`, whose host attribute is `.hostname` — there is no `.host`.)
- **Fix:** `from w3lib import url as w3url`; the per-URL line now prints `URL -> <status> | host: <w3url.parse_url(u).hostname>`.
- **Test:** `tests/test_examples.py::test_multi_stage_records_steps_and_prints_host` (asserts the exact line plus `step_1` / `step_2`).
- **Status:** ✅ Fixed

### KI-13 · 🟡 · various — cosmetic cluster
- **Root cause / fix:** six cosmetic defects, all fixed: `Running...s` for in-flight runs → `Running...`; a bogus `Z` appended to `isoformat()` timestamps that already end in `+00:00`; a stale docstring header; an unreachable `return None`; unused server repo methods; and committed credentials (resolved under KI-3).
- **Test:** `tests/test_templates.py::test_no_running_s_bug`, `tests/test_templates.py::test_no_bogus_z_suffix`, `tests/test_routes.py::test_detail_running_run_no_bogus_s`.
- **Status:** ✅ Fixed

### KI-14 · 🟠 · `examples/` — no `sys.path` bootstrap
- **Root cause:** the `examples/*.py` scripts imported `client.pulse_tracker` with no path bootstrap, so `python examples/x.py` from any cwd other than the repo root raised `ModuleNotFoundError: No module named 'client'`.
- **Fix:** each example inserts the repo root (resolved from `__file__`, therefore cwd-independent) onto `sys.path` before importing `client.pulse_tracker`.
- **Test:** `tests/test_examples.py` runs every example in-process; a separate from-`C:\` probe confirmed all execute with exit code 0.
- **Status:** ✅ Fixed

### B15 · 🟠 · `client/pulse_tracker.py` — MongoDB required at import time
- **Root cause:** an eager `_repo` class attribute opened a live MongoDB connection when the module was imported, so `import client.pulse_tracker` hung (≈18 s server-selection timeout) and then died with no reachable MongoDB.
- **Fix:** the repository is resolved lazily; a `_repository_override` seam lets tests inject a mongomock repo, and importing the module never connects.
- **Test:** `tests/test_client_tracker.py::test_import_does_not_connect` (subprocess import with no MongoDB), `::test_override_seam_records_run`.
- **Status:** ✅ Fixed

### B16 · 🟡 · `client/pulse_tracker.py` — `__exit__` clobbered the signal-marked `TERMINATED`
- **Root cause:** on Ctrl+C the signal handler marked the run `TERMINATED`, but `__exit__` then overwrote the status with `FAILED`, losing the termination.
- **Fix:** `__exit__` preserves an already-`TERMINATED` status (and the `termination_reason`); the global `threading.excepthook` marks worker-thread failures `TERMINATED` the same way.
- **Test:** `tests/test_client_tracker.py::test_terminated_not_clobbered` (`_mark_terminated` + `__exit__(KeyboardInterrupt)` → `TERMINATED`), `::test_live_tracker_registry`; end-to-end `tests/test_examples.py::test_threaded_workers_terminated`.
- **Status:** ✅ Fixed

### B17 · 🟡 · `server/pulseChecker.py` — `app.log` written CWD-relative
- **Root cause:** the `RotatingFileHandler` used a CWD-relative `app.log`, so its location varied with the launch directory and it was untracked by git.
- **Fix:** the handler path is module-relative (`server/app.log`) with a guard ensuring exactly one handler.
- **Test:** `tests/test_config.py::test_single_app_and_handler`, `::test_handler_guard_idempotent`.
- **Status:** ✅ Fixed

### B18 · 🟡 · `server/templates/detail.html` — no auto-refresh
- **Root cause:** the `refresh` interval was passed only to `index.html`, so an open detail page never updated on its own.
- **Fix:** `detail.html` carries the same refresh `<meta>` tag, driven by the single `AUTO_REFRESH_INTERVAL` knob.
- **Test:** `tests/test_routes.py::test_detail_auto_refresh`.
- **Status:** ✅ Fixed

### B19 · 🟡 · `server/database.py` — `_setup_indexes()` never called
- **Root cause:** `_setup_indexes()` was defined but `MongoRepository.__init__` never invoked it server-side, so the `script_name` / `status` indexes were only ever created by the client.
- **Fix:** `MongoRepository.__init__` now calls `_setup_indexes()`.
- **Test:** `tests/test_config.py::test_indexes_created_on_init`, `::test_indexes_exist_on_mongomock`.
- **Status:** ✅ Fixed

### B20 · 🟡 · config plumbing — split refresh knobs
- **Root cause:** the client carried `AUTO_REFRESH` / `WEBHOOK` fields and an `AUTO_REFRESH_SEC` knob unrelated to the server's `AUTO_REFRESH_INTERVAL`, so it was unclear what actually controlled the dashboard refresh.
- **Fix:** the server's `AUTO_REFRESH_INTERVAL` (sourced from `config.AUTO_REFRESH`) is the single source of truth; the client's refresh/webhook fields are documented as reserved (`B20: reserved`).
- **Test:** `tests/test_config.py::test_refresh_knob_single_source`, `::test_client_knobs_documented_as_reserved`.
- **Status:** ✅ Fixed

### B21 · 🟡 · client + `server/database.py` — deprecated `return_document=True`
- **Root cause:** `find_one_and_update(..., return_document=True)` used the deprecated boolean alias.
- **Fix:** replaced with the explicit `return_document=ReturnDocument.AFTER`.
- **Test:** `tests/test_config.py::test_no_deprecated_return_document_true` (no `return_document=True`; `ReturnDocument.AFTER` present wherever `find_one_and_update` is used).
- **Status:** ✅ Fixed

### B22 · ⚪ · repo hygiene — no `.gitignore`, tests, or LICENSE
- **Root cause:** the repo shipped without a `.gitignore`, any tests, or a `LICENSE`, so build artifacts were untracked and there was no automated verification.
- **Fix:** added `.gitignore` (Python / venv / cache / log / env patterns), `pytest.ini`, a `tests/` suite (7 modules, 56 tests), this `BUGS.md`, and an **MIT `LICENSE`** (© 2026 PulseTether contributors); `pyproject.toml` now declares `license`.
- **Test:** `tests/test_packaging.py::test_repo_hygiene_files_exist` (asserts the `LICENSE` exists), `::test_gitignore_covers_artifacts`.
- **Status:** ✅ Fixed

<!-- BUG-DETAILS -->