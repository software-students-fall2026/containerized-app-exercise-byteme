"""Unit tests for the refrigerator analysis pipeline, with fake detectors."""

from unittest.mock import MagicMock, patch

import pytest

from pipeline import (
    LAYER_CONFIDENCE,
    OBJECT_CONFIDENCE,
    FridgePipeline,
    NoLayersDetectedError,
    build_inventory_payload,
    build_shelf_record,
    filter_objects,
)

SIZE = {"image_width": 100, "image_height": 100}
FRIDGE = {"class": "refrigerator", "confidence": 0.9, "bbox": [0, 0, 100, 100]}
MILK = {"class": "milk", "confidence": 0.8, "bbox": [0, 0, 50, 25]}
APPLE = {"class": "apple", "confidence": 0.7, "bbox": [0, 60, 10, 70]}


def fake_pipeline(objects, found_layers):
    """Build a pipeline whose detectors return fixed results."""
    object_detector = MagicMock()
    object_detector.detect_objects.return_value = {**SIZE, "objects": objects}
    layer_detector = MagicMock()
    layer_detector.detect_layers.return_value = {**SIZE, "layers": found_layers}
    return FridgePipeline(object_detector, layer_detector)


def test_filter_objects_removes_refrigerator():
    """The fridge itself is not inventory, and the input is not changed."""
    original = {**SIZE, "objects": [FRIDGE, MILK]}

    result = filter_objects(original)

    assert result["objects"] == [MILK]
    assert result["image_width"] == 100
    assert original["objects"] == [FRIDGE, MILK]


def test_build_shelf_record():
    """A layer and its occupancy become one shelf in the web app's format."""
    layer = {"layer_id": "layer_2", "objects": [APPLE, MILK, APPLE]}
    occupancy = {
        "layer_id": "layer_2",
        "occupancy_ratio": 0.15,
        "status": "low_stock",
        "alert": True,
    }

    assert build_shelf_record(layer, occupancy) == {
        "shelf_id": "S2",
        "fill_ratio": 0.15,
        "status": "low_stock",
        "detected": ["apple", "milk"],
        "missing": [],
        "alert": True,
    }


def test_build_shelf_record_mismatch():
    """Records for different layers cannot be combined."""
    with pytest.raises(ValueError, match="do not match"):
        build_shelf_record({"layer_id": "layer_1"}, {"layer_id": "layer_2"})


def test_build_inventory_payload_counts_and_shelves():
    """Counts add up objects across shelves; one shelf per layer."""
    layer_records = [
        {"layer_id": "layer_1", "objects": [MILK, MILK]},
        {"layer_id": "layer_2", "objects": [APPLE]},
    ]
    occupancy = [
        {"layer_id": "layer_1", "occupancy_ratio": 0.5, "status": "x", "alert": 0},
        {"layer_id": "layer_2", "occupancy_ratio": 0.1, "status": "y", "alert": 1},
    ]

    payload = build_inventory_payload(layer_records, occupancy)

    assert payload["counts"] == {"milk": 2, "apple": 1}
    assert [s["shelf_id"] for s in payload["shelves"]] == ["S1", "S2"]


def test_build_inventory_payload_length_mismatch():
    """Different numbers of layers and results are an error."""
    with pytest.raises(ValueError):
        build_inventory_payload([{"layer_id": "layer_1", "objects": []}], [])


def test_analyze_full_run():
    """Objects are filtered, assigned to layers and turned into shelf results."""
    pipeline = fake_pipeline(
        [FRIDGE, MILK, APPLE],
        [
            {"confidence": 0.9, "bbox": [0, 0, 100, 50]},
            {"confidence": 0.9, "bbox": [0, 50, 100, 100]},
        ],
    )

    payload = pipeline.analyze(b"image")

    assert payload["counts"] == {"milk": 1, "apple": 1}
    top = payload["shelves"][0]
    bottom = payload["shelves"][1]
    assert (top["shelf_id"], top["fill_ratio"], top["status"]) == (
        "S1",
        0.25,
        "medium_stock",
    )
    assert top["detected"] == ["milk"]
    assert (bottom["shelf_id"], bottom["status"], bottom["alert"]) == (
        "S2",
        "low_stock",
        True,
    )


def test_analyze_passes_confidences():
    """Each detector receives the image and its own confidence threshold."""
    pipeline = fake_pipeline([], [{"confidence": 0.9, "bbox": [0, 0, 100, 100]}])

    pipeline.analyze(b"image")

    pipeline.object_detector.detect_objects.assert_called_once_with(
        b"image", confidence=OBJECT_CONFIDENCE
    )
    pipeline.layer_detector.detect_layers.assert_called_once_with(
        b"image", confidence=LAYER_CONFIDENCE
    )


def test_analyze_empty_image():
    """Empty image data is rejected before any detector runs."""
    pipeline = fake_pipeline([], [])

    with pytest.raises(ValueError, match="cannot be empty"):
        pipeline.analyze(b"")

    pipeline.object_detector.detect_objects.assert_not_called()


def test_analyze_no_layers():
    """An image with no detected shelves raises NoLayersDetectedError."""
    pipeline = fake_pipeline([MILK], [])

    with pytest.raises(NoLayersDetectedError):
        pipeline.analyze(b"image")


def test_default_detectors_are_created():
    """Without injected detectors, the real detector classes are built."""
    with patch("pipeline.ShelfDetector") as shelf, patch(
        "pipeline.LayerDetector"
    ) as layer:
        pipeline = FridgePipeline()

    assert pipeline.object_detector is shelf.return_value
    assert pipeline.layer_detector is layer.return_value
