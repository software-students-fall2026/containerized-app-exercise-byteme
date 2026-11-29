"""Check occupancy alerts across ML helpers, storage, and the web API."""

import importlib.util
from pathlib import Path

import pytest


def load_ml_module(name):
    """Load an ML helper without mixing up subsystem module names."""
    project_root = Path(__file__).resolve().parents[2]
    path = project_root / "machine-learning-client" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"ml_{name}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(name="ml_tools")
def fake_service_tools():
    """Provide real ML occupancy and database helpers without loading YOLO."""
    return load_ml_module("occupancy"), load_ml_module("db")


@pytest.mark.parametrize(
    "case",
    [
        (0.0, "empty", True),
        (0.10, "low_stock", True),
        (0.199, "low_stock", True),
        (0.20, "medium_stock", False),
        (0.50, "medium_stock", False),
        (0.80, "high_stock", False),
        (0.999, "high_stock", False),
        (1.0, "full", False),
    ],
)
def test_shelf_alert_consistency(client, collection, ml_tools, case):
    """Preserve occupancy alerts through storage and API formatting."""
    ratio, expected_status, expected_alert = case

    # A unit shelf with one box gives a controlled occupancy ratio.
    boxes = [] if ratio == 0 else [(0.0, 0.0, ratio, 1.0)]
    analysis = ml_tools[0].analyze_layer(
        "layer_1",
        (0.0, 0.0, 1.0, 1.0),
        boxes,
    )

    assert analysis["status"] == expected_status
    assert analysis["alert"] is expected_alert

    shelf = {
        "shelf_id": "S1",
        "fill_ratio": analysis["occupancy_ratio"],
        "status": analysis["status"],
        "detected": [],
        "missing": [],
        "alert": analysis["alert"],
    }

    ml_tools[1].save_record(collection, {"bottle": 2}, shelves=[shelf])

    latest = ml_tools[1].get_latest(collection)
    assert latest["shelves"] == [shelf]
    assert ml_tools[1].get_history(collection)[0]["shelves"] == [shelf]

    response = client.get("/api/inventory")
    assert response.status_code == 200
    data = response.get_json()

    assert data["shelves"] == [shelf]
    assert data["fill_history"]["datasets"] == [
        {"label": "S1", "data": [analysis["occupancy_ratio"]]}
    ]

    expected_alerts = (
        [{"shelf_id": "S1", "status": expected_status, "missing": []}]
        if expected_alert
        else []
    )
    assert data["alerts"] == expected_alerts

    # Legacy item-count alerts remain separate from shelf occupancy alerts.
    assert data["low_stock"] == ["bottle"]
