"""
pulse_tracker.py
----------------
Drop-in tracker for any Python script.

USAGE — context manager:
    with ScriptTracker("my_script", group="etl") as t:
        t.set(status="SKIPPED", script_name="renamed_script")
        t.set_meta(env="prod", version="2.1")
        t.set_custom(rows=500, source="s3")

USAGE — decorator with name:
    @ScriptTracker("my_script", group="etl")
    def run(): ...

USAGE — decorator without parens:
    @ScriptTracker
    def run(): ...

USAGE — update from anywhere in your codebase:
    ScriptTracker.patch(status="WARNING", rows_done=100)

CONFIGURATION (env vars):
    MONGO_URI          MongoDB connection string
    DB_NAME            Database name           (default: panopticon)
    AUTO_REFRESH_SEC   Dashboard refresh hint  (default: 3)
    ALERT_WEBHOOK      Webhook URL for alerts  (default: "")
"""

import time
import os
import platform
import signal
import traceback
import inspect
import contextvars
import functools
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import wraps
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Context variable — lets patch() find the active tracker from anywhere
# ---------------------------------------------------------------------------
_current_tracker: contextvars.ContextVar["ScriptTracker"] = contextvars.ContextVar(
    "current_tracker", default=None
)

# Top-level fields that live directly on the MongoDB document (not nested)
_TOP_LEVEL_FIELDS = frozenset({
    "script_name", "group", "status", "run_number",
    "start_time", "end_time", "duration_sec", "error", "sys_info",
})


# ---------------------------------------------------------------------------
# Process-global hook registry (KI-8)
# ---------------------------------------------------------------------------
# Previously every ScriptTracker() instance registered its own atexit
# callback, wrapped threading.excepthook (nesting one layer deeper each time)
# and re-installed the signal handlers.  Scripts creating trackers in a loop
# grew state unboundedly and a single error could be reported N times.
# Now: the hooks are installed exactly once per process and dispatch to every
# tracker that is currently inside a tracked context.
_LIVE_TRACKERS: list["ScriptTracker"] = []
_process_hooks_installed: bool = False


def _install_process_hooks() -> None:
    """Install the atexit / signal / threading.excepthook dispatchers once."""
    global _process_hooks_installed
    if _process_hooks_installed:
        return
    _process_hooks_installed = True

    import atexit

    def _global_atexit() -> None:
        for tracker in list(_LIVE_TRACKERS):
            tracker._atexit_handler()

    # Layer 1: atexit fires on sys.exit(), end-of-script, Ctrl+C, SIGTERM.
    # os._exit() (and SIGKILL) are the only exits it misses.
    atexit.register(_global_atexit)

    def _global_signal_handler(signum, frame) -> None:
        for tracker in list(_LIVE_TRACKERS):
            tracker._signal_handler(signum, frame)
        # Layer 2: restore the default handler and re-raise so the process
        # actually exits.
        try:
            signal.signal(signum, signal.SIG_DFL)
        except (OSError, ValueError):
            pass
        os.kill(os.getpid(), signum)

    _sigs = [signal.SIGINT, signal.SIGTERM]
    if hasattr(signal, "SIGHUP"):   _sigs.append(signal.SIGHUP)    # terminal closed / SSH drop
    if hasattr(signal, "SIGBREAK"): _sigs.append(signal.SIGBREAK)  # Windows Ctrl+Break
    if hasattr(signal, "SIGABRT"):  _sigs.append(signal.SIGABRT)   # abort() / some crashes

    for sig in _sigs:
        try:
            signal.signal(sig, _global_signal_handler)
        except (OSError, ValueError):
            pass  # can only register signals on the main thread

    import threading
    _orig_excepthook = threading.excepthook

    def _global_thread_excepthook(args) -> None:
        # Layer 3: uncaught exceptions in worker threads.
        for tracker in list(_LIVE_TRACKERS):
            tracker._mark_terminated(
                reason="Uncaught exception in thread " + repr(args.thread.name) + ": "
                       + args.exc_type.__name__ + ": " + str(args.exc_value)
            )
        _orig_excepthook(args)

    threading.excepthook = _global_thread_excepthook


# ---------------------------------------------------------------------------
# Retry decorator for MongoDB operations
# ---------------------------------------------------------------------------
def _retry_mongo(retries: int = 3, delay: float = 1.0):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            last_exc = None
            for attempt in range(retries):
                try:
                    return func(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    if attempt < retries - 1:
                        time.sleep(delay * (attempt + 1))
            raise last_exc
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Immutable configuration
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class _Config:
    MONGO_URI: str
    DB_NAME: str
    AUTO_REFRESH: int   # B20: reserved — refresh hint. The server owns
                        # AUTO_REFRESH_INTERVAL; this knob is unused client-side.
    WEBHOOK: str        # B20: reserved — future alert webhook target.


def _load_config() -> _Config:
    return _Config(
        MONGO_URI=os.environ.get(
            "MONGO_URI", ""
        ),
        DB_NAME=os.environ.get("DB_NAME", "panopticon"),
        AUTO_REFRESH=int(os.environ.get("AUTO_REFRESH_SEC", 3)),
        WEBHOOK=os.environ.get("ALERT_WEBHOOK", ""),
    )


# ---------------------------------------------------------------------------
# MongoDB repository (singleton — one connection per process)
# ---------------------------------------------------------------------------
class _MongoRepository:
    _instance: Optional["_MongoRepository"] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._init()
        return cls._instance

    def _init(self):
        from pymongo import MongoClient
        cfg = _load_config()
        self.client = MongoClient(cfg.MONGO_URI, serverSelectionTimeoutMS=5_000)
        self.db = self.client[cfg.DB_NAME]
        self._setup_indexes()

    @_retry_mongo()
    def _setup_indexes(self):
        from pymongo import ASCENDING, DESCENDING
        self.db.runs.create_index([("script_name", ASCENDING), ("start_time", DESCENDING)])
        self.db.runs.create_index([("status", ASCENDING)])
        self.db.runs.create_index([("group", ASCENDING)])

    @_retry_mongo()
    def get_next_run_number(self, script_name: str) -> int:
        from pymongo import ReturnDocument  # B21: not the deprecated bare True
        doc = self.db.counters.find_one_and_update(
            {"_id": script_name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,
        )
        return doc["seq"]

    @_retry_mongo()
    def save_run(self, run_data: dict) -> str:
        result = self.db.runs.insert_one(run_data)
        return str(result.inserted_id)

    @_retry_mongo()
    def update_run(self, run_id: str, update_data: dict):
        from bson import ObjectId
        self.db.runs.update_one({"_id": ObjectId(run_id)}, {"$set": update_data})

    @_retry_mongo()
    def get_latest_runs(self) -> list:
        pipeline = [
            {"$sort": {"start_time": -1}},
            {"$group": {"_id": "$script_name", "latest_run": {"$first": "$$ROOT"}}},
        ]
        return [doc["latest_run"] for doc in self.db.runs.aggregate(pipeline)]


# ---------------------------------------------------------------------------
# ScriptTracker
# ---------------------------------------------------------------------------
class ScriptTracker:
    """
    Universal Python script tracker with full overwrite support.

    Any field — including script_name, status, group, meta, custom fields —
    can be overwritten at any point during the run via:

        tracker.set(key=value, ...)          # overwrite top-level or nested fields
        tracker.set_meta(key=value, ...)     # overwrite/add meta info
        tracker.set_custom(key=value, ...)   # overwrite/add custom fields
        ScriptTracker.patch(key=value, ...)  # same as set(), from anywhere in code
    """

    # B15: test/embedding seam — assign a fake repository here (e.g. mongomock).
    _repository_override: Optional[Any] = None

    @property
    def _repo(self) -> "_MongoRepository":
        """
        B15: lazily build the singleton repository. Importing this module must
        NOT require a reachable MongoDB; a connection error (if any) surfaces
        only on first *use* — entering a tracking context.
        """
        override = ScriptTracker._repository_override
        if override is not None:
            return override
        return _MongoRepository()

    def __init__(self, script_name=None, group: Optional[str] = None):
        # Support @ScriptTracker (no parens) — script_name will be the function
        if callable(script_name):
            self._func = script_name
            self.script_name: Optional[str] = script_name.__qualname__.split(".")[0]
        else:
            self._func = None
            self.script_name = script_name

        self.group = group
        self._reset_state()
        self._register_signals()

    # ------------------------------------------------------------------
    # State management
    # ------------------------------------------------------------------

    def _reset_state(self):
        """Wipe all per-run state — safe to reuse the instance."""
        self.run_id:           Optional[str]   = None
        self.start_time:       Optional[float] = None
        self.run_number:       Optional[int]   = None
        self.status:           str             = "RUNNING"
        self.custom_fields:    dict            = {}
        self.meta_info:        dict            = {}
        self.requests_stats:   defaultdict     = defaultdict(int)
        self._cv_token                         = None
        self._orig_requests_send               = None
        self._orig_urllib_open                 = None
        self._terminated:      bool            = False

    def _register_signals(self):
        """
        KI-8: the three hook layers (atexit / signals / threading.excepthook)
        are installed exactly once per process by _install_process_hooks() and
        dispatch to every tracker currently in _LIVE_TRACKERS.
        """
        _install_process_hooks()

    # ------------------------------------------------------------------
    # Name / sys info helpers
    # ------------------------------------------------------------------

    def _detect_name(self) -> str:
        if self.script_name and isinstance(self.script_name, str):
            return self.script_name

        skip = {"__enter__", "__call__", "wrapper", "<module>", "ScriptTracker"}
        for frame_info in inspect.stack()[2:]:
            frame = frame_info.frame
            func_name = frame_info.function
            if "self" in frame.f_locals:
                cls_name = frame.f_locals["self"].__class__.__name__
                if cls_name not in skip:
                    return cls_name
            if func_name and func_name not in skip:
                return func_name

        try:
            import __main__
            fname = getattr(__main__, "__file__", None)
            if fname:
                return os.path.splitext(os.path.basename(fname))[0]
        except Exception:
            pass

        return "UnknownScript"

    @staticmethod
    def _sys_info() -> dict:
        return {
            "os":             platform.system(),
            "python_version": platform.python_version(),
            "node":           platform.node(),
        }

    # ------------------------------------------------------------------
    # Context-manager protocol
    # ------------------------------------------------------------------

    def __enter__(self) -> "ScriptTracker":
        self._reset_state()
        self.script_name = self._detect_name()
        self.start_time  = time.time()
        self.run_number  = self._repo.get_next_run_number(self.script_name)

        run_data = {
            "script_name":   self.script_name,
            "group":         self.group,
            "run_number":    self.run_number,
            "start_time":    datetime.now(timezone.utc),
            "status":        self.status,
            "sys_info":      self._sys_info(),
            "requests":      {},
            "meta_info":     {},
            "custom_fields": {},
        }
        self.run_id = self._repo.save_run(run_data)
        self._enable_http_tracking()
        self._cv_token = _current_tracker.set(self)
        _LIVE_TRACKERS.append(self)  # KI-8: global hooks dispatch to this tracker
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._disable_http_tracking()

        try:
            _LIVE_TRACKERS.remove(self)  # KI-8: this tracker's run is over
        except ValueError:
            pass

        if self._cv_token is not None:
            _current_tracker.reset(self._cv_token)

        # Resolve final status FIRST — only override if the user didn't set
        # a custom status (e.g. "WARNING", "SKIPPED") during the run.
        if self._terminated:
            # B16: a signal / thread hook already marked this run TERMINATED
            # (and persisted it to Mongo).  Ctrl+C raises KeyboardInterrupt
            # through __exit__ — TERMINATED must not be clobbered to FAILED.
            self.status = "TERMINATED"
        elif exc_type:
            self.status = "FAILED"
        elif self.status == "RUNNING":
            # Normal completion — no custom status was set
            self.status = "SUCCESS"
        # else: user called tracker.set(status="WARNING") etc. — keep it

        duration = time.time() - self.start_time

        update = {
            "end_time":      datetime.now(timezone.utc),
            "duration_sec":  round(duration, 4),
            "requests":      dict(self.requests_stats),
            "meta_info":     self.meta_info,
            "custom_fields": self.custom_fields,
            "status":        self.status,
        }

        if exc_type:
            update["error"] = "".join(
                traceback.format_exception(exc_type, exc_val, exc_tb)
            )

        self._repo.update_run(self.run_id, update)
        return False  # never suppress exceptions

    # ------------------------------------------------------------------
    # Decorator protocol
    # ------------------------------------------------------------------

    def __call__(self, *args, **kwargs):
        # Pattern A: @ScriptTracker (no parens) — self._func is set
        if self._func is not None:
            with self:
                return self._func(*args, **kwargs)

        # Pattern B: @ScriptTracker("name", group="g") — first arg is the function
        if len(args) == 1 and callable(args[0]) and not kwargs:
            func = args[0]
            if not (self.script_name and isinstance(self.script_name, str)):
                self.script_name = func.__qualname__.split(".")[0]
            captured_group = self.group
            captured_name  = self.script_name

            @wraps(func)
            def wrapper(*w_args, **w_kwargs):
                tracker = ScriptTracker(captured_name, group=captured_group)
                with tracker:
                    return func(*w_args, **w_kwargs)

            return wrapper

        raise TypeError(
            "ScriptTracker received unexpected arguments. "
            "Use @ScriptTracker or @ScriptTracker('name', group='g')."
        )

    # ------------------------------------------------------------------
    # ✏️  OVERWRITE API  (instance methods)
    # ------------------------------------------------------------------

    def set(self, **kwargs) -> "ScriptTracker":
        """
        Overwrite any field on the run document — top-level or nested.

        Top-level fields (written directly to the document root):
            script_name, group, status, run_number, start_time,
            end_time, duration_sec, error, sys_info

        Nested fields — use their parent key:
            meta_info     → use set_meta() or set(meta_info={...})
            custom_fields → use set_custom() or set(custom_fields={...})

        Examples:
            tracker.set(status="SKIPPED")
            tracker.set(script_name="new_name", group="batch")
            tracker.set(status="WARNING", custom_fields={"flag": True})
        """
        if not self.run_id:
            # Called before __enter__ — just buffer the values
            for key, value in kwargs.items():
                self._apply_locally(key, value)
            return self

        db_update: dict = {}

        for key, value in kwargs.items():
            self._apply_locally(key, value)

            if key in _TOP_LEVEL_FIELDS:
                db_update[key] = value
            elif key == "meta_info" and isinstance(value, dict):
                for mk, mv in value.items():
                    db_update[f"meta_info.{mk}"] = mv
            elif key == "custom_fields" and isinstance(value, dict):
                for ck, cv in value.items():
                    db_update[f"custom_fields.{ck}"] = cv
            else:
                # Unknown key — write as a top-level field anyway
                db_update[key] = value

        if db_update:
            self._repo.update_run(self.run_id, db_update)

        return self  # fluent chaining: tracker.set(...).set(...)

    def set_meta(self, **kwargs) -> "ScriptTracker":
        """
        Overwrite / add meta_info fields.

        Example:
            tracker.set_meta(env="prod", version="3.1", operator="alice")
        """
        self.meta_info.update(kwargs)
        if self.run_id:
            self._repo.update_run(
                self.run_id,
                {f"meta_info.{k}": v for k, v in kwargs.items()}
            )
        return self

    def set_custom(self, **kwargs) -> "ScriptTracker":
        """
        Overwrite / add custom_fields.

        Example:
            tracker.set_custom(rows_processed=500, source="s3", retries=2)
        """
        self.custom_fields.update(kwargs)
        if self.run_id:
            self._repo.update_run(
                self.run_id,
                {f"custom_fields.{k}": v for k, v in kwargs.items()}
            )
        return self

    def _apply_locally(self, key: str, value: Any):
        """Mirror an update onto the in-memory instance state."""
        if key == "script_name":
            self.script_name = value
        elif key == "group":
            self.group = value
        elif key == "status":
            self.status = value
        elif key == "meta_info" and isinstance(value, dict):
            self.meta_info.update(value)
        elif key == "custom_fields" and isinstance(value, dict):
            self.custom_fields.update(value)
        # other keys are only persisted to Mongo, not mirrored locally

    # ------------------------------------------------------------------
    # ✏️  OVERWRITE API  (class methods — callable from anywhere)
    # ------------------------------------------------------------------

    @classmethod
    def patch(cls, **kwargs) -> None:
        """
        Overwrite any field on the *currently active* tracker from anywhere
        in your code — no need to pass the tracker instance around.

        Supports the same keys as set(), set_meta(), set_custom().
        Meta and custom fields can be passed directly:

            ScriptTracker.patch(status="WARNING")
            ScriptTracker.patch(rows=500, env="prod")   # auto-routed to correct bucket
            ScriptTracker.patch(group="nightly")

        Routing rules:
            Known top-level fields  → written to document root
            Everything else         → written to custom_fields
        """
        tracker: Optional["ScriptTracker"] = _current_tracker.get()
        if tracker is None:
            return  # silently no-op outside a tracked context

        top: dict    = {}
        custom: dict = {}

        for key, value in kwargs.items():
            if key in _TOP_LEVEL_FIELDS or key in ("meta_info", "custom_fields"):
                top[key] = value
            else:
                custom[key] = value

        if top:
            tracker.set(**top)
        if custom:
            tracker.set_custom(**custom)

    @classmethod
    def get_active(cls) -> Optional["ScriptTracker"]:
        """Return the currently active tracker, or None."""
        return _current_tracker.get()

    # ------------------------------------------------------------------
    # HTTP request auto-tracking
    # ------------------------------------------------------------------

    def record_request(self, response) -> None:
        code = getattr(response, "status_code",
               getattr(response, "code", "UNKNOWN"))
        self.requests_stats[str(code)] += 1
        self._repo.update_run(self.run_id, {"requests": dict(self.requests_stats)})

    def _enable_http_tracking(self) -> None:
        try:
            import requests as req_lib
            original_send = req_lib.Session.send
            self._orig_requests_send = original_send
            tracker = self

            def _patched_send(session_self, request, **kw):
                response = original_send(session_self, request, **kw)
                tracker.record_request(response)
                return response

            req_lib.Session.send = _patched_send
        except ImportError:
            pass

        try:
            import urllib.request as urllib_req
            original_open = urllib_req.OpenerDirector.open
            self._orig_urllib_open = original_open
            tracker = self

            def _patched_open(opener_self, fullurl, data=None, timeout=None):
                response = (
                    original_open(opener_self, fullurl, data)
                    if timeout is None
                    else original_open(opener_self, fullurl, data, timeout)
                )
                tracker.record_request(response)
                return response

            urllib_req.OpenerDirector.open = _patched_open
        except ImportError:
            pass

    def _disable_http_tracking(self) -> None:
        try:
            import requests as req_lib
            if self._orig_requests_send is not None:
                req_lib.Session.send = self._orig_requests_send
        except ImportError:
            pass

        try:
            import urllib.request as urllib_req
            if self._orig_urllib_open is not None:
                urllib_req.OpenerDirector.open = self._orig_urllib_open
        except ImportError:
            pass

    # ------------------------------------------------------------------
    # Signal handler
    # ------------------------------------------------------------------

    def _mark_terminated(self, reason: str = "TERMINATED") -> None:
        """Write TERMINATED to Mongo once, idempotently."""
        if not self.run_id:
            return
        if getattr(self, "_terminated", False):
            return  # already marked, don't double-write
        self._terminated = True
        try:
            self._repo.update_run(self.run_id, {
                "status": "TERMINATED",
                "end_time": datetime.now(timezone.utc),
                "termination_reason": reason,
            })
        except Exception:
            pass  # best-effort -- process is dying

    def _atexit_handler(self) -> None:
        """
        Fires on virtually every exit path:
          - Normal script end that somehow missed __exit__
          - sys.exit() / raise SystemExit
          - Ctrl+C (SIGINT)
          - kill (SIGTERM)
          - Unhandled exception in main thread
        Only skips: SIGKILL and os._exit().
        """
        # If the run already finished cleanly via __exit__, status != RUNNING
        if self.run_id and self.status == "RUNNING":
            self._mark_terminated(reason="atexit: process exited while status was RUNNING")

    def _signal_handler(self, signum, frame) -> None:
        """
        Marks this run TERMINATED (idempotently).  The process-global
        dispatcher installed by _install_process_hooks() restores the default
        handler and re-raises the signal so the process actually exits (KI-8).
        """
        sig_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        self._mark_terminated(reason=f"Signal received: {sig_name}")

    # ------------------------------------------------------------------
    # Repr
    # ------------------------------------------------------------------

    def __repr__(self) -> str:
        return (
            f"<ScriptTracker name={self.script_name!r} group={self.group!r} "
            f"run_id={self.run_id!r} status={self.status!r}>"
        )


# ---------------------------------------------------------------------------
# Smoke test  (python pulse_tracker.py)
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("Running smoke test …\n")

    # 1. Context manager — full overwrite API
    print("Test 1: context manager + set/set_meta/set_custom/patch")
    with ScriptTracker("smoke_test", group="tests") as t:
        # Overwrite top-level fields
        t.set(script_name="smoke_test_renamed", group="ci")
        t.set(status="WARNING")

        # Overwrite meta info
        t.set_meta(env="test", version="2.0", operator="alice")

        # Overwrite custom fields
        t.set_custom(rows=500, source="local")

        # Patch from "anywhere" (simulates a helper function calling it)
        ScriptTracker.patch(rows=999, status="RUNNING", group="nightly")

        # Fluent chaining
        t.set(status="SUCCESS").set_meta(reviewed=True).set_custom(final_rows=999)

        print(t)

    # 2. Decorator with name + group
    print("\nTest 2: decorator")

    @ScriptTracker("smoke_decorator", group="tests")
    def job():
        ScriptTracker.patch(source="decorated", env="staging")
        return "done"

    print(job())
    print("\nSmoke test passed.")