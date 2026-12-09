"""
Production entry point — serves the PulseTether dashboard with Waitress.

Usage:
    python server/main.py            # works from any CWD (config is module-relative)

Host/port come from server/config.json (dashboard_host / dashboard_port) —
KI-11: nothing is hardcoded anymore.  KI-7: the Flask app is created exactly
once, by importing the module-level `app` from pulseChecker.
"""
from waitress import serve

from config import CONFIG
from pulseChecker import app  # module-level app: created once (KI-7)

if __name__ == "__main__":
    serve(
        app,
        host=CONFIG.DASHBOARD_HOST,
        port=CONFIG.DASHBOARD_PORT,
        threads=4,               # Handle concurrent requests
        connection_limit=100,    # Max simultaneous connections
        channel_timeout=30,      # Request timeout in seconds
    )