import time
import logging
import functools
from pymongo import MongoClient, ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import ConnectionFailure

log = logging.getLogger("pulsetether.database")


def retry_mongo(retries=3, delay=1):
    """Decorator to retry MongoDB operations gracefully."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(retries):
                try:
                    return func(*args, **kwargs)
                except ConnectionFailure:
                    if attempt == retries - 1:
                        raise
                    time.sleep(delay * (attempt + 1))
            return None  # only reachable when retries <= 0

        return wrapper

    return decorator


class MongoRepository:
    """
    Data-access layer for the PulseTether dashboard.

    Connection target resolution (highest priority first):
      1. explicit ``uri`` / ``db_name`` keyword arguments      (KI-5)
      2. the ``config`` argument (any object exposing MONGO_URI / DB_NAME)
      3. the module-level CONFIG loaded from server/config.json

    Environment-variable overrides (MONGO_URI / DB_NAME) are applied by the
    caller -- pulseChecker.create_app() -- so this class stays unit-testable.
    """

    def __init__(self, config=None, uri: str = None, db_name: str = None):
        from config import CONFIG
        cfg = config or CONFIG
        self.uri = uri or cfg.MONGO_URI
        self.db_name = db_name or cfg.DB_NAME
        # Fail fast (5 s) when MongoDB is down instead of pymongo's 30 s default.
        self.client = MongoClient(self.uri, serverSelectionTimeoutMS=5_000)
        self.db = self.client[self.db_name]
        try:
            # B19: actually create the indexes on the server side.
            self._setup_indexes()
        except Exception:
            # Indexes are a performance nicety -- never fatal at startup.
            log.warning("Index setup skipped (MongoDB unreachable?)", exc_info=True)

    @retry_mongo()
    def _setup_indexes(self):
        """Auto-create indexes for performance."""
        self.db.runs.create_index([("script_name", ASCENDING), ("start_time", DESCENDING)])
        self.db.runs.create_index([("status", ASCENDING)])

    @retry_mongo()
    def get_next_run_number(self, script_name: str) -> int:
        """Auto-increment sequence per script (kept for API symmetry with the client)."""
        seq_doc: dict = self.db.counters.find_one_and_update(
            {"_id": script_name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=ReturnDocument.AFTER,  # B21: no more deprecated True
        )
        return seq_doc["seq"]

    @retry_mongo()
    def save_run(self, run_data: dict) -> str:
        result = self.db.runs.insert_one(run_data)
        return str(result.inserted_id)

    @retry_mongo()
    def update_run(self, run_id: str, update_data: dict):
        from bson import ObjectId
        self.db.runs.update_one({"_id": ObjectId(run_id)}, {"$set": update_data})

    @retry_mongo()
    def get_latest_runs(self):
        """Aggregation pipeline to get the last run of ALL scripts."""
        pipeline = [
            {"$sort": {"start_time": -1}},
            {"$group": {
                "_id": "$script_name",
                "latest_run": {"$first": "$$ROOT"}
            }}
        ]
        return [doc["latest_run"] for doc in self.db.runs.aggregate(pipeline)]
