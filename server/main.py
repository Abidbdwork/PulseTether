"""
Production entry point — serves the PulseTether dashboard with Waitress.

Usage (all equivalent — config.json is resolved module-relative, KI-2):
    python server/main.py            # from the repo root
    cd server && python main.py      # from inside server/
    python -m server.main            # as a module (sys.path is bootstrapped below)

Host/port come from server/config.json (dashboard_host / dashboard_port) —
KI-11: nothing is hardcoded anymore.  KI-7: the Flask app is created exactly
once, by importing the module-level `app` from pulseChecker.
"""
import os
import sys

# server/ is not a package (no __init__.py), so under `python -m server.main`
# the repo root would be the only import root and `from config import ...`
# would fail.  Prepend this file's own directory so the sibling imports below
# resolve no matter how the process was started.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from waitress import serve

from config import CONFIG
from pulseChecker import app  # module-level app: created once (KI-7)

if __name__ == "__main__":
    host = CONFIG.DASHBOARD_HOST
    port = CONFIG.DASHBOARD_PORT
    # 0.0.0.0 / :: bind every interface; show a clickable local URL instead.
    shown = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host

    # Waitress prints nothing on startup (unlike the Flask dev server), so a
    # correct run would otherwise look like a hung terminal.  Announce it.
    print("PulseTether dashboard (Waitress)", flush=True)
    print(f"  Dashboard : http://{shown}:{port}/", flush=True)
    print(f"  Health    : http://{shown}:{port}/health/liveness", flush=True)
    print(f"  Database  : {CONFIG.DB_NAME}  (server/config.json)", flush=True)
    print("  Press CTRL+C to stop.\n", flush=True)

    serve(
        app,
        host=host,
        port=port,
        threads=4,               # Handle concurrent requests
        connection_limit=100,    # Max simultaneous connections
        channel_timeout=30,      # Request timeout in seconds
    )