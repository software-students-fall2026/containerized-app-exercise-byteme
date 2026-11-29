"""Coordinate refrigerator detection, assignment and occupancy analysis."""

from collections import Counter
from threading import Lock

from detector import ShelfDetector
from layer_detector import LayerDetector
from layer_assignment import assign_objects_to_layers
from occupancy import analyze_layers


OBJECT_CONFIDENCE = 0.10
LAYER_CONFIDENCE = 0.25
OVERLAP_THRESHOLD = 0.50

EXCLUDED_CLASSES = frozenset({"refrigerator"})


class NoLayersDetectedError(ValueError):
    """Raised when no refrigerator storage layers are detected."""


def filter_objects(object_detections):
    """Remove non-inventory objects without modifying the input."""
    return {
        **object_detections,
        "objects": [
            obj
            for obj in object_detections["objects"]
            if obj["class"] not in EXCLUDED_CLASSES
        ],
    }


def build_shelf_record(layer_record, occupancy_result):
    """Convert internal layer data into the web application's schema."""
    if layer_record["layer_id"] != occupancy_result["layer_id"]:
        raise ValueError("Layer records and occupancy results do not match")

    layer_number = layer_record["layer_id"].removeprefix("layer_")
    detected = sorted({obj["class"] for obj in layer_record["objects"]})

    return {
        "shelf_id": f"S{layer_number}",
        "fill_ratio": occupancy_result["occupancy_ratio"],
        "status": occupancy_result["status"],
        "detected": detected,
        "missing": [],
        "alert": occupancy_result["alert"],
    }


def build_inventory_payload(layer_records, occupancy_results):
    """Build the inventory payload shared by Flask and MongoDB."""
    shelves = []
    counts = Counter()

    for layer, result in zip(layer_records, occupancy_results, strict=True):
        shelves.append(build_shelf_record(layer, result))

        counts.update(obj["class"] for obj in layer["objects"])

    return {
        "counts": dict(counts),
        "shelves": shelves,
    }


class FridgePipeline:  # pylint: disable=too-few-public-methods
    """Execute the complete refrigerator inventory analysis pipeline."""

    def __init__(self, object_detector=None, layer_detector=None):
        """Initialize reusable detectors or accept injected detectors."""
        self.object_detector = (
            object_detector if object_detector is not None else ShelfDetector()
        )

        self.layer_detector = (
            layer_detector if layer_detector is not None else LayerDetector()
        )

        self._inference_lock = Lock()

    def analyze(self, image_bytes):
        """Analyze an image and return JSON-compatible inventory results."""
        if not image_bytes:
            raise ValueError("Image data cannot be empty")

        # Modules 1 and 2A: Run both YOLO detectors.
        # Prevent concurrent requests from sharing mutable model state.
        with self._inference_lock:
            object_detections = self.object_detector.detect_objects(
                image_bytes,
                confidence=OBJECT_CONFIDENCE,
            )

            layer_detections = self.layer_detector.detect_layers(
                image_bytes,
                confidence=LAYER_CONFIDENCE,
            )

        if not layer_detections["layers"]:
            raise NoLayersDetectedError("No refrigerator storage layers detected")

        # Remove non-inventory objects before layer assignment.
        object_detections = filter_objects(object_detections)

        # Module 2B: Assign objects to individual storage layers.
        layer_records = assign_objects_to_layers(
            object_detections,
            layer_detections,
            threshold=OVERLAP_THRESHOLD,
        )

        # Module 3: Calculate occupancy and stock status.
        occupancy_results = analyze_layers(layer_records)

        # Adapt internal ML results to the shared inventory schema.
        return build_inventory_payload(
            layer_records,
            occupancy_results,
        )
