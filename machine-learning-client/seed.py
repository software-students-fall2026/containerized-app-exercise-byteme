"""Insert repeatable demo shelf snapshots without replacing real inventory."""

from datetime import datetime, timezone

from db import get_collection
from occupancy import stock_status

DEMO_TAG = "fridge-demo-v1"


def demo_snapshots():
    """Return shelf snapshots using the shared occupancy status policy."""

    def shelf(shelf_id, ratio, detected):
        """Build a shelf record using the production status calculation."""
        return {
            "shelf_id": shelf_id,
            "fill_ratio": ratio,
            "status": stock_status(ratio),
            "detected": detected,
            "missing": [],
        }

    observations = [
        (
            9,
            [
                shelf("S1", 1.0, ["apple", "banana"]),
                shelf("S2", 0.90, ["bottle"]),
                shelf("S3", 0.50, ["orange"]),
            ],
        ),
        (
            10,
            [
                shelf("S1", 0.50, ["apple"]),
                shelf("S2", 0.20, ["bottle"]),
                shelf("S3", 0.10, ["orange"]),
            ],
        ),
        (
            11,
            [
                shelf("S1", 0.0, []),
                shelf("S2", 0.10, ["bottle"]),
                shelf("S3", 0.50, ["orange"]),
            ],
        ),
    ]

    return [
        {
            "_id": f"{DEMO_TAG}-{hour}",
            "demo_seed": DEMO_TAG,
            "timestamp": datetime(2026, 11, 28, hour, tzinfo=timezone.utc),
            "shelves": shelves,
        }
        for hour, shelves in observations
    ]


def seed_database(collection):
    """Insert missing demo snapshots and return the number inserted."""
    inserted = 0

    for snapshot in demo_snapshots():
        result = collection.update_one(
            {"_id": snapshot["_id"]},
            {"$setOnInsert": snapshot},
            upsert=True,
        )
        if result.upserted_id is not None:
            inserted += 1

    return inserted


def main():
    """Seed the configured database and close the connection."""
    collection = get_collection()

    try:
        inserted = seed_database(collection)
        print(f"Inserted {inserted} demo snapshots.")
    finally:
        collection.database.client.close()


if __name__ == "__main__":
    main()
