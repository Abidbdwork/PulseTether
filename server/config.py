"""
Central configuration loader for the PulseTether server.

The config file lives next to this module (server/config.json) so the server
can be started from ANY working directory (fixes KI-2).  Point the
CONFIG_PATH environment variable at a different file to override the location.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

_DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config.json"


@dataclass(frozen=True)
class Config:
    MONGO_URI: str
    DB_NAME: str
    AUTO_REFRESH: int
    WEBHOOK: str
    DASHBOARD_HOST: str   # KI-11: dashboard_host/dashboard_port are now actually used
    DASHBOARD_PORT: int


def load_config(path: Optional[os.PathLike] = None) -> Config:
    cfg_path = Path(path or os.environ.get("CONFIG_PATH") or _DEFAULT_CONFIG_PATH)
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config missing at {cfg_path}")
    with open(cfg_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return Config(
        MONGO_URI=data.get("mongo_uri", "mongodb://localhost:27017"),
        DB_NAME=data.get("db_name", "panopticon"),
        AUTO_REFRESH=int(data.get("auto_refresh_sec", 3)),
        WEBHOOK=data.get("alert_webhook", ""),
        DASHBOARD_HOST=data.get("dashboard_host", "0.0.0.0"),
        DASHBOARD_PORT=int(data.get("dashboard_port", 8888)),
    )


CONFIG = load_config()
