"""Tests for repeatable demo inventory seeding."""

from datetime import datetime, timezone
from unittest.mock import patch

import mongomock
import pytest

from seed import DEMO_TAG, demo_snapshots, main, seed_database


@pytest.fixture(name="collection")
def fake_collection():
    """Return an isolated MongoDB collection."""
    return mongomock.MongoClient(tz_aware=True).snack_tracker.inventory


def test_seed_inserts_shelf_history(collection):
    """Insert dated snapshots with all fields needed by the shelf API."""
    assert seed_database(collection) == 3

    records = list(collection.find().sort("timestamp", 1))

    assert [record["timestamp"].hour for record in records] == [9, 10, 11]
    assert all(record["demo_seed"] == DEMO_TAG for record in records)
    assert all(
        record["timestamp"].utcoffset().total_seconds() == 0 for record in records
    )

    required = {"shelf_id", "fill_ratio", "status", "detected", "missing"}
    statuses = set()

    for record in records:
        for shelf in record["shelves"]:
            assert required <= shelf.keys()
            assert 0 <= shelf["fill_ratio"] <= 1
            statuses.add(shelf["status"])

    assert statuses == {"empty", "low_stock", "in_stock", "unknown"}


def test_seed_is_repeatable_and_preserves_existing_data(collection):
    """Avoid duplicates, replacing existing demo data, or touching real data."""
    real_record = {
        "_id": "real-snapshot",
        "timestamp": datetime(2026, 11, 28, 12, tzinfo=timezone.utc),
        "shelves": [],
    }
    collection.insert_one(real_record)

    assert seed_database(collection) == 3

    demo_id = demo_snapshots()[0]["_id"]
    collection.update_one({"_id": demo_id}, {"$set": {"reviewed": True}})
    before = list(collection.find().sort("_id", 1))

    assert seed_database(collection) == 0
    assert list(collection.find().sort("_id", 1)) == before
    assert collection.count_documents({}) == 4
    assert collection.find_one({"_id": "real-snapshot"}) == real_record


def test_main_reports_inserted_snapshots(collection, capsys):
    """Run the command entry point with fake MongoDB."""
    with patch("seed.get_collection", return_value=collection):
        main()

    assert "Inserted 3 demo snapshots." in capsys.readouterr().out
