"""Unit tests for assigning detected objects to refrigerator layers."""

import json

import pytest

from layer_assignment import (
    assign_objects_to_layers,
    box_area,
    find_best_layer,
    initialize_layer_records,
    intersection_area,
    overlap_ratio,
    save_layer_records,
    sort_layers,
    validate_image_dimensions,
    vertical_center,
)


def make_layer(top, bottom, confidence=0.9):
    """Build a full-width layer detection between two y coordinates."""
    return {"confidence": confidence, "bbox": [0, top, 100, bottom]}


def make_object(box, name="milk"):
    """Build an object detection with the given xyxy box."""
    return {"class": name, "confidence": 0.8, "bbox": list(box)}


def make_detections(objects, layers, width=100, height=300):
    """Build matching object and layer detection results."""
    return (
        {"image_width": width, "image_height": height, "objects": objects},
        {"image_width": width, "image_height": height, "layers": layers},
    )


def test_box_area():
    """Verify the area of a simple rectangle."""
    assert box_area((0, 0, 10, 20)) == 200


def test_box_area_rejects_invalid_box():
    """Verify that a box without positive area is rejected."""
    with pytest.raises(ValueError):
        box_area((10, 10, 10, 20))


def test_intersection_area_overlapping_and_disjoint():
    """Verify intersection area for overlapping and separate boxes."""
    assert intersection_area((0, 0, 10, 10), (5, 5, 15, 15)) == 25
    assert intersection_area((0, 0, 10, 10), (20, 20, 30, 30)) == 0


def test_overlap_ratio_inside_and_partial():
    """Verify the proportion of an object located inside a layer."""
    layer = (0, 0, 100, 100)

    assert overlap_ratio((10, 10, 20, 20), layer) == 1.0
    assert overlap_ratio((90, 0, 110, 10), layer) == 0.5


def test_vertical_center():
    """Verify the vertical center of a box."""
    assert vertical_center((0, 10, 5, 30)) == 20


def test_sort_layers_orders_top_to_bottom():
    """Verify that unordered layers are sorted by vertical position."""
    layers = [make_layer(200, 300), make_layer(0, 100), make_layer(100, 200)]

    result = sort_layers(layers)

    assert [layer["bbox"][1] for layer in result] == [0, 100, 200]


def test_initialize_layer_records_names_layers_by_order():
    """Verify layer ids follow vertical order, not input order."""
    records = initialize_layer_records([make_layer(100, 200), make_layer(0, 100)])

    assert [record["layer_id"] for record in records] == ["layer_1", "layer_2"]
    assert records[0]["bounds"] == [0.0, 0.0, 100.0, 100.0]
    assert records[0]["objects"] == []


def test_find_best_layer_picks_largest_overlap():
    """Verify that an object goes to the layer containing most of it."""
    layers = initialize_layer_records([make_layer(0, 100), make_layer(100, 200)])

    best = find_best_layer((10, 80, 20, 120), layers, 0.5)

    assert best["layer_id"] == "layer_1"


def test_find_best_layer_below_threshold_returns_none():
    """Verify that a weakly overlapping object is not assigned."""
    layers = initialize_layer_records([make_layer(0, 100)])

    assert find_best_layer((10, 90, 20, 190), layers, 0.5) is None


def test_validate_image_dimensions_mismatch():
    """Verify that different image sizes are rejected."""
    objects, layers = make_detections([], [])
    layers["image_width"] = 200

    with pytest.raises(ValueError, match="do not match"):
        validate_image_dimensions(objects, layers)


def test_validate_image_dimensions_non_positive():
    """Verify that non-positive image sizes are rejected."""
    objects, layers = make_detections([], [], width=0)

    with pytest.raises(ValueError, match="positive"):
        validate_image_dimensions(objects, layers)


def test_assign_objects_to_layers_groups_by_layer():
    """Verify objects are grouped into ordered layers."""
    objects, layers = make_detections(
        [
            make_object((10, 10, 30, 40), "milk"),
            make_object((10, 110, 30, 140), "apple"),
            make_object((50, 120, 70, 150), "egg"),
        ],
        [make_layer(100, 200), make_layer(0, 100)],
    )

    records = assign_objects_to_layers(objects, layers)

    assert [record["layer_id"] for record in records] == ["layer_1", "layer_2"]
    assert [obj["class"] for obj in records[0]["objects"]] == ["milk"]
    assert [obj["class"] for obj in records[1]["objects"]] == ["apple", "egg"]


def test_assign_objects_to_layers_input_order_does_not_matter():
    """Verify that shuffled layer input gives the same assignment."""
    objects, layers_a = make_detections(
        [make_object((10, 10, 30, 40))],
        [make_layer(0, 100), make_layer(100, 200)],
    )
    _, layers_b = make_detections(
        [],
        [make_layer(100, 200), make_layer(0, 100)],
    )

    assert assign_objects_to_layers(objects, layers_a) == assign_objects_to_layers(
        objects, layers_b
    )


def test_assign_objects_to_layers_ignores_unassigned_objects():
    """Verify that an object outside every layer is dropped."""
    objects, layers = make_detections(
        [make_object((10, 250, 30, 290))],
        [make_layer(0, 100)],
    )

    records = assign_objects_to_layers(objects, layers)

    assert records[0]["objects"] == []


def test_assign_objects_to_layers_with_no_objects_or_layers():
    """Verify empty inputs produce empty or object-free records."""
    objects, layers = make_detections([], [])
    assert not assign_objects_to_layers(objects, layers)

    objects, layers = make_detections([], [make_layer(0, 100)])
    assert assign_objects_to_layers(objects, layers)[0]["objects"] == []


def test_assign_objects_to_layers_boundary_object_goes_to_larger_overlap():
    """Verify an object straddling a boundary joins the layer with more overlap."""
    objects, layers = make_detections(
        [make_object((10, 70, 30, 110))],
        [make_layer(0, 100), make_layer(100, 200)],
    )

    records = assign_objects_to_layers(objects, layers, threshold=0.5)

    assert len(records[0]["objects"]) == 1
    assert records[1]["objects"] == []


def test_assign_objects_to_layers_rejects_invalid_threshold():
    """Verify that a threshold outside 0-1 is rejected."""
    objects, layers = make_detections([], [])

    with pytest.raises(ValueError, match="threshold"):
        assign_objects_to_layers(objects, layers, threshold=1.5)


def test_assign_objects_to_layers_rejects_mismatched_images():
    """Verify mismatched image sizes are rejected before assignment."""
    objects, layers = make_detections([], [], width=100)
    layers["image_width"] = 50

    with pytest.raises(ValueError, match="do not match"):
        assign_objects_to_layers(objects, layers)


def test_save_layer_records_writes_json(tmp_path):
    """Verify grouped records are saved as readable JSON."""
    records = [{"layer_id": "layer_1", "objects": []}]
    output = tmp_path / "nested" / "layers.json"

    saved = save_layer_records(records, output)

    assert saved == output
    assert json.loads(output.read_text(encoding="utf-8")) == records
