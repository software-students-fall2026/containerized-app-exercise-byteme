"""Insert repeatable demo shelf snapshots without replacing real inventory."""

from datetime import datetime, timezone

from db import get_collection

DEMO_TAG = "fridge-demo-v1"


def demo_snapshots():
    """Return historical snapshots using the agreed shelf data contract."""
    observations = [
        (
            9,
            [
                {
                    "shelf_id": "S1",
                    "fill_ratio": 0.65,
                    "status": "in_stock",
                    "detected": ["apple", "banana"],
                    "missing": [],
                },
                {
                    "shelf_id": "S2",
                    "fill_ratio": 0.50,
                    "status": "in_stock",
                    "detected": ["bottle"],
                    "missing": [],
                },
            ],
        ),
        (
            10,
            [
                {
                    "shelf_id": "S1",
                    "fill_ratio": 0.20,
                    "status": "low_stock",
                    "detected": ["apple"],
                    "missing": ["banana"],
                },
                {
                    "shelf_id": "S2",
                    "fill_ratio": 0.40,
                    "status": "in_stock",
                    "detected": ["bottle"],
                    "missing": [],
                },
            ],
        ),
        (
            11,
            [
                {
                    "shelf_id": "S1",
                    "fill_ratio": 0.05,
                    "status": "empty",
                    "detected": [],
                    "missing": ["apple", "banana"],
                },
                {
                    "shelf_id": "S2",
                    "fill_ratio": 0.45,
                    "status": "in_stock",
                    "detected": ["bottle"],
                    "missing": ["orange"],
                },
                {
                    "shelf_id": "S3",
                    "fill_ratio": 0.0,
                    "status": "unknown",
                    "detected": [],
                    "missing": [],
                },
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
