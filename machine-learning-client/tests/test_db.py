"""Tests for inventory database helpers."""

# pylint: disable=redefined-outer-name

from datetime import datetime, timezone
import importlib.util
from pathlib import Path
from unittest.mock import patch

import mongomock
import pytest
from pymongo.errors import PyMongoError

from db import get_collection, get_history, get_latest, save_record, serialize


@pytest.fixture
def collection():
    """Return an isolated fake inventory collection."""
    return mongomock.MongoClient(tz_aware=True).fridge_tracker.inventory


def test_get_collection_uses_environment(monkeypatch):
    """Use the configured URI and agreed database names."""
    monkeypatch.setenv("MONGO_URI", "mongodb://example:27017")

    with patch("db.MongoClient") as mock_client:
        result = get_collection()

    mock_client.assert_called_once_with(
        "mongodb://example:27017",
        tz_aware=True,
        serverSelectionTimeoutMS=5000,
    )
    assert result is mock_client.return_value["fridge_tracker"]["inventory"]


def test_save_record(collection):
    """Save counts with a UTC timestamp and return JSON-safe data."""
    result = save_record(collection, {"bottle": 2})
    stored = collection.find_one()

    assert collection.count_documents({}) == 1
    assert stored["counts"] == {"bottle": 2}
    assert isinstance(stored["timestamp"], datetime)
    assert stored["timestamp"].utcoffset().total_seconds() == 0
    assert result["counts"] == {"bottle": 2}
    assert "_id" not in result
    assert datetime.fromisoformat(result["timestamp"]).utcoffset().total_seconds() == 0


def test_serialize_preserves_original():
    """Convert a timestamp and remove ID without changing the input."""
    timestamp = datetime(2026, 11, 20, tzinfo=timezone.utc)
    record = {"_id": "internal", "timestamp": timestamp, "counts": {}}

    result = serialize(record)

    assert result == {"timestamp": timestamp.isoformat(), "counts": {}}
    assert record["_id"] == "internal"
    assert record["timestamp"] is timestamp


def test_serialize_naive_timestamp():
    """Treat MongoDB's naive datetimes as UTC."""
    result = serialize({"timestamp": datetime(2026, 11, 20)})
    assert result["timestamp"] == "2026-11-20T00:00:00+00:00"


def test_empty_collection(collection):
    """Return sensible results before any snapshots exist."""
    assert get_latest(collection) is None
    assert get_history(collection) == []


def test_latest_and_history(collection):
    """Choose the newest records and return history oldest first."""
    for hour in (11, 9, 10):
        collection.insert_one(
            {
                "timestamp": datetime(2026, 11, 20, hour, tzinfo=timezone.utc),
                "counts": {"bottle": hour},
            }
        )

    latest = get_latest(collection)
    history = get_history(collection, limit=2)

    assert latest["counts"] == {"bottle": 11}
    assert "_id" not in latest
    assert [record["counts"]["bottle"] for record in history] == [10, 11]
    assert all("_id" not in record for record in history)


@pytest.mark.parametrize("limit", [0, -1])
def test_history_rejects_invalid_limit(collection, limit):
    """Prevent nonpositive limits from returning unlimited history."""
    with pytest.raises(ValueError, match="at least 1"):
        get_history(collection, limit=limit)


@pytest.fixture
def shelves():
    """Return shelf results in the format consumed by the dashboard."""
    return [
        {
            "shelf_id": "S1",
            "fill_ratio": 0.1,
            "status": "low_stock",
            "missing": ["milk"],
            "alert": True,
        }
    ]


def test_save_counts_and_shelves(collection, shelves):
    """Persist shelf results alongside counts and return JSON-safe data."""
    result = save_record(collection, {"bottle": 2}, shelves=shelves)
    stored = collection.find_one()

    assert stored["counts"] == {"bottle": 2}
    assert stored["shelves"] == shelves
    assert stored["timestamp"].utcoffset().total_seconds() == 0
    assert result["shelves"] == shelves
    assert "_id" not in result
    assert isinstance(result["timestamp"], str)


def test_save_shelves_without_counts(collection, shelves):
    """Allow shelf-only snapshots without inventing item counts."""
    result = save_record(collection, shelves=shelves)

    assert isinstance(result["counts"], dict)
    assert not result["counts"]
    assert get_latest(collection)["shelves"] == shelves


def test_count_only_record_keeps_original_shape(collection):
    """Keep existing callers and historical count-only records compatible."""
    result = save_record(collection, {"bottle": 2})

    assert set(result) == {"timestamp", "counts"}
    assert "shelves" not in collection.find_one()
    assert get_latest(collection) == get_history(collection)[0]


def test_empty_shelves_are_preserved(collection):
    """Distinguish an explicitly empty shelf list from omitted shelf data."""
    save_record(collection, shelves=[])

    assert get_latest(collection)["shelves"] == []


def test_saving_does_not_modify_or_retain_input_shelves(collection, shelves):
    """Keep caller-owned nested data separate from the returned snapshot."""
    result = save_record(collection, shelves=shelves)
    result["shelves"][0]["missing"].append("eggs")

    assert shelves[0]["missing"] == ["milk"]
    assert get_latest(collection)["shelves"][0]["missing"] == ["milk"]
    assert "_id" not in shelves[0]


def test_history_preserves_mixed_snapshot_formats(collection, shelves):
    """Return old and new snapshot shapes in timestamp order."""
    collection.insert_many(
        [
            {
                "timestamp": datetime(2026, 11, 28, 11, tzinfo=timezone.utc),
                "counts": {},
                "shelves": shelves,
            },
            {
                "timestamp": datetime(2026, 11, 28, 10, tzinfo=timezone.utc),
                "counts": {"bottle": 4},
            },
        ]
    )

    history = get_history(collection)

    assert "shelves" not in history[0]
    assert history[1]["shelves"] == shelves
    assert get_latest(collection) == history[1]
    assert all("_id" not in record for record in history)
    assert all(isinstance(record["timestamp"], str) for record in history)


def test_save_propagates_database_failure(collection, shelves):
    """Let the ML service handle failed writes instead of reporting success."""
    with patch.object(collection, "insert_one", side_effect=PyMongoError("offline")):
        with pytest.raises(PyMongoError, match="offline"):
            save_record(collection, shelves=shelves)

    assert collection.count_documents({}) == 0


def test_saved_shelves_produce_dashboard_history_and_alerts(collection, shelves):
    """Check stored shelf snapshots against the real web dashboard formatter."""
    formatter_path = Path(__file__).resolve().parents[2] / "web-app" / "chart_data.py"
    spec = importlib.util.spec_from_file_location("web_chart_data", formatter_path)
    formatter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(formatter)

    save_record(collection, shelves=shelves)
    data = formatter.build_dashboard_data(get_history(collection))

    assert data["shelves"] == shelves
    assert data["fill_history"]["datasets"] == [{"label": "S1", "data": [0.1]}]
    assert data["alerts"] == [
        {"shelf_id": "S1", "status": "low_stock", "missing": ["milk"]}
    ]
    assert data["current"] == {"labels": [], "data": []}
