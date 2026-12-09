import json
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    MONGO_URI: str
    DB_NAME: str
    AUTO_REFRESH: int
    WEBHOOK: str


def load_config(path="config.json") -> Config:
    if not os.path.exists(path):
        raise FileNotFoundError(f"Config missing at {path}")
    with open(path, "r") as f:
        data = json.load(f)
    return Config(
        MONGO_URI=data.get("mongo_uri", "mongodb://localhost:27017/"),
        DB_NAME=data.get("db_name", "build_monitoring"),
        AUTO_REFRESH=data.get("auto_refresh_sec", 10),
        WEBHOOK=data.get("alert_webhook", "")
    )


CONFIG = load_config()
