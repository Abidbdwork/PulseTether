import time
import functools
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import ConnectionFailure


def retry_mongo(retries=3, delay=1):
    """Decorator to retry MongoDB operations gracefully."""

    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(retries):
                try:
                    return func(*args, **kwargs)
                except ConnectionFailure as e:
                    if attempt == retries - 1:
                        raise e
                    time.sleep(delay * (attempt + 1))
            return None

        return wrapper

    return decorator


class MongoRepository:
    def __init__(self, config=None):
        from config import CONFIG
        cfg = config or CONFIG
        self.client = MongoClient(cfg.MONGO_URI)
        self.db = self.client[cfg.DB_NAME]

    @retry_mongo()
    def _setup_indexes(self):
        """Auto-create indexes for performance."""
        self.db.runs.create_index([("script_name", ASCENDING), ("start_time", DESCENDING)])
        self.db.runs.create_index([("status", ASCENDING)])

    @retry_mongo()
    def get_next_run_number(self, script_name: str) -> int:
        """Auto-increment sequence per script."""
        seq_doc: dict = self.db.counters.find_one_and_update(
            {"_id": script_name},
            {"$inc": {"seq": 1}},
            upsert=True,
            return_document=True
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
