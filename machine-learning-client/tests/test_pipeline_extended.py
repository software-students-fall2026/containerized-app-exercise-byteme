"""Test pipeline orchestration with fake detectors and real geometry helpers."""

from copy import deepcopy
from unittest.mock import Mock, patch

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


@pytest.fixture(name="detections")
def sample_detections():
    """Provide two shelves, duplicate object classes and irrelevant detections."""
    return (
        {
            "image_width": 100,
            "image_height": 100,
            "objects": [
                {"class": "refrigerator", "confidence": 0.99, "bbox": [0, 0, 100, 100]},
                {"class": "apple", "confidence": 0.9, "bbox": [0, 0, 10, 10]},
                {"class": "apple", "confidence": 0.9, "bbox": [5, 0, 15, 10]},
                {"class": "bottle", "confidence": 0.9, "bbox": [0, 50, 50, 100]},
                {"class": "cup", "confidence": 0.9, "bbox": [120, 120, 130, 130]},
            ],
        },
        {
            "image_width": 100,
            "image_height": 100,
            "layers": [
                {"confidence": 0.9, "bbox": [0, 50, 100, 100]},
                {"confidence": 0.9, "bbox": [0, 0, 100, 50]},
            ],
        },
    )


def fake_pipeline(detections):
    """Build a pipeline with reusable mock inference dependencies."""
    object_detector = Mock()
    layer_detector = Mock()
    object_detector.detect_objects.return_value = detections[0]
    layer_detector.detect_layers.return_value = detections[1]
    return FridgePipeline(object_detector, layer_detector)


def test_pipeline_connects_detection_assignment_and_occupancy(detections):
    """Map layers top-to-bottom, merge overlaps and exclude irrelevant objects."""
    original = deepcopy(detections)
    pipeline = fake_pipeline(detections)
    result = pipeline.analyze(b"fake-model-input")

    pipeline.object_detector.detect_objects.assert_called_once_with(
        b"fake-model-input", confidence=OBJECT_CONFIDENCE
    )
    pipeline.layer_detector.detect_layers.assert_called_once_with(
        b"fake-model-input", confidence=LAYER_CONFIDENCE
    )
    assert result["counts"] == {"apple": 2, "bottle": 1}
    assert result["shelves"] == [
        {
            "shelf_id": "S1",
            "fill_ratio": 0.03,
            "status": "low_stock",
            "detected": ["apple"],
            "missing": [],
            "alert": True,
        },
        {
            "shelf_id": "S2",
            "fill_ratio": 0.5,
            "status": "medium_stock",
            "detected": ["bottle"],
            "missing": [],
            "alert": False,
        },
    ]
    assert detections == original


def test_pipeline_reports_detected_but_empty_shelves(detections):
    """Recognized empty shelves are valid results, not absent-layer failures."""
    detections[0]["objects"] = []
    result = fake_pipeline(detections).analyze(b"fake-model-input")
    assert not result["counts"]
    assert len(result["shelves"]) == 2
    assert all(shelf["status"] == "empty" for shelf in result["shelves"])
    assert all(shelf["alert"] is True for shelf in result["shelves"])
    assert all(shelf["fill_ratio"] == 0 for shelf in result["shelves"])


def test_pipeline_rejects_empty_input_before_inference(detections):
    """Avoid model calls when the supplied image is empty."""
    pipeline = fake_pipeline(detections)
    with pytest.raises(ValueError, match="cannot be empty"):
        pipeline.analyze(b"")
    pipeline.object_detector.detect_objects.assert_not_called()
    pipeline.layer_detector.detect_layers.assert_not_called()


def test_pipeline_distinguishes_no_layers(detections):
    """Return the dedicated error used by the Flask API for HTTP 422."""
    detections[1]["layers"] = []
    with pytest.raises(NoLayersDetectedError, match="No refrigerator storage layers"):
        fake_pipeline(detections).analyze(b"fake-model-input")


def test_pipeline_propagates_model_errors(detections):
    """Let the API handle model failures rather than returning partial results."""
    pipeline = fake_pipeline(detections)
    pipeline.object_detector.detect_objects.side_effect = RuntimeError("model failed")
    with pytest.raises(RuntimeError, match="model failed"):
        pipeline.analyze(b"fake-model-input")
    pipeline.layer_detector.detect_layers.assert_not_called()


def test_filter_objects_preserves_input(detections):
    """Filter refrigerator boxes while retaining other objects and dimensions."""
    original = deepcopy(detections[0])
    filtered = filter_objects(detections[0])
    assert filtered["image_width"] == 100
    assert filtered["image_height"] == 100
    assert [obj["class"] for obj in filtered["objects"]] == [
        "apple",
        "apple",
        "bottle",
        "cup",
    ]
    assert detections[0] == original


def test_shelf_mapping_preserves_api_fields():
    """Rename internal fields and deduplicate/sort detected category names."""
    layer = {
        "layer_id": "layer_12",
        "objects": [{"class": name} for name in ["cup", "apple", "cup"]],
    }
    occupancy = {
        "layer_id": "layer_12",
        "occupancy_ratio": 1.0,
        "status": "full",
        "alert": False,
    }
    assert build_shelf_record(layer, occupancy) == {
        "shelf_id": "S12",
        "fill_ratio": 1.0,
        "status": "full",
        "detected": ["apple", "cup"],
        "missing": [],
        "alert": False,
    }


def test_shelf_mapping_rejects_mismatched_ids():
    """Do not attach one layer's occupancy result to a different shelf."""
    with pytest.raises(ValueError, match="do not match"):
        build_shelf_record({"layer_id": "layer_1"}, {"layer_id": "layer_2"})


@pytest.mark.parametrize("layers,results", [([{}], []), ([], [{}])])
def test_payload_rejects_mismatched_result_lengths(layers, results):
    """Strict pairing prevents silently dropping layers or results."""
    with pytest.raises(ValueError):
        build_inventory_payload(layers, results)


def test_empty_payload():
    """The payload builder handles empty input consistently."""
    assert build_inventory_payload([], []) == {"counts": {}, "shelves": []}


def test_default_models_are_constructed_without_loading_yolo():
    """Patch both model constructors before creating the production pipeline."""
    with patch("pipeline.ShelfDetector") as object_factory, patch(
        "pipeline.LayerDetector"
    ) as layer_factory:
        pipeline = FridgePipeline()
    object_factory.assert_called_once_with()
    layer_factory.assert_called_once_with()
    assert pipeline.object_detector is object_factory.return_value
    assert pipeline.layer_detector is layer_factory.return_value


def test_pipeline_reuses_injected_models(detections):
    """Reuse both detectors across successive requests without constructors."""
    with patch("pipeline.ShelfDetector") as object_factory, patch(
        "pipeline.LayerDetector"
    ) as layer_factory:
        pipeline = fake_pipeline(detections)
        pipeline.analyze(b"first")
        pipeline.analyze(b"second")
    object_factory.assert_not_called()
    layer_factory.assert_not_called()
    assert pipeline.object_detector.detect_objects.call_count == 2
    assert pipeline.layer_detector.detect_layers.call_count == 2
