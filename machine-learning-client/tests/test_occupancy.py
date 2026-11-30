"""Verify shelf geometry and occupancy policy without models or MongoDB."""

from copy import deepcopy
import json
from math import inf, nan, nextafter
from random import Random

import pytest

from occupancy import (
    analyze_layer,
    analyze_layers,
    merge_intervals,
    stock_status,
    union_area,
    validate_box,
)


@pytest.mark.parametrize(
    "box,expected",
    [
        ([0, 0, 4, 5], (0.0, 0.0, 4.0, 5.0)),
        ((-2, -1, 2, 3), (-2.0, -1.0, 2.0, 3.0)),
        (["0", "1", "2", "3"], (0.0, 1.0, 2.0, 3.0)),
    ],
)
def test_validate_box_accepts_finite_positive_rectangles(box, expected):
    """Accept numeric coordinates, including valid negative origins."""
    assert validate_box(box) == expected


def test_validate_box_accepts_coordinate_generator():
    """Support a single-use iterable as documented by the geometry API."""
    assert validate_box(value for value in [0, 0, 2, 3]) == (0.0, 0.0, 2.0, 3.0)


@pytest.mark.parametrize(
    "box",
    [
        [],
        [0, 0, 1],
        [0, 0, 1, 1, 2],
        [0, 0, 0, 1],
        [0, 0, 1, 0],
        [2, 0, 1, 1],
        [0, 2, 1, 1],
        [nan, 0, 1, 1],
        [0, -inf, 1, 1],
        [0, 0, inf, 1],
        [0, 0, 1, nan],
        ["invalid", 0, 1, 1],
    ],
)
def test_validate_box_rejects_invalid_coordinates(box):
    """Reject malformed, nonfinite, inverted and zero-area rectangles."""
    with pytest.raises(ValueError):
        validate_box(box)


@pytest.mark.parametrize(
    "intervals,expected",
    [
        ([], []),
        ([(3, 4), (0, 1)], [[0, 1], [3, 4]]),
        ([(0, 3), (1, 2)], [[0, 3]]),
        ([(0, 2), (1, 3), (2, 4)], [[0, 4]]),
        ([(1, 2), (0, 1)], [[0, 2]]),
        ([(0, 1), (0, 1)], [[0, 1]]),
    ],
)
def test_merge_intervals_handles_overlap_and_touching(intervals, expected):
    """Merge overlaps and shared endpoints without changing caller data."""
    original = deepcopy(intervals)
    assert merge_intervals(iter(intervals)) == expected
    assert intervals == original


@pytest.mark.parametrize(
    "boxes,expected",
    [
        ([], 0),
        ([(1, 1, 3, 3)], 4),
        ([(0, 0, 2, 2), (1, 1, 3, 3)], 7),
        ([(0, 0, 4, 4), (1, 1, 2, 2)], 16),
        ([(0, 0, 2, 2), (0, 0, 2, 2)], 4),
        ([(0, 0, 1, 1), (3, 3, 4, 4)], 2),
        ([(0, 0, 2, 2), (2, 0, 4, 2)], 8),
        ([(-2, -2, 2, 2)], 4),
        ([(-2, -2, 6, 6)], 16),
        ([(4, 0, 5, 1), (-2, -2, -1, -1)], 0),
        ([(0, 1, 4, 2), (1, 0, 2, 4)], 7),
    ],
)
def test_union_area_counts_overlap_once_and_clips(boxes, expected):
    """Check area independently for overlaps, clipping, gaps and empty input."""
    original = deepcopy(boxes)
    assert union_area(iter(boxes), (0, 0, 4, 4)) == pytest.approx(expected)
    assert boxes == original


@pytest.mark.parametrize("seed", range(20))
def test_union_area_matches_independent_integer_grid(seed):
    """Compare the sweep algorithm with a separate occupied-cell calculation."""
    random = Random(seed)
    boxes = []
    for _ in range(6):
        left, right = sorted(random.sample(range(-2, 7), 2))
        top, bottom = sorted(random.sample(range(-2, 7), 2))
        boxes.append((left, top, right, bottom))

    expected = sum(
        any(
            left <= x < right and top <= y < bottom
            for left, top, right, bottom in boxes
        )
        for x in range(4)
        for y in range(4)
    )
    assert union_area(boxes, (0, 0, 4, 4)) == expected
    assert union_area(list(reversed(boxes)) + boxes, (0, 0, 4, 4)) == expected


@pytest.mark.parametrize(
    "boxes,bounds",
    [
        ([], (0, 0, 0, 1)),
        ([(0, 0, 0, 1)], (0, 0, 4, 4)),
        ([(0, 0, inf, 1)], (0, 0, 4, 4)),
    ],
)
def test_union_area_rejects_invalid_geometry(boxes, bounds):
    """Invalid bounds and object boxes fail instead of producing bad ratios."""
    with pytest.raises(ValueError):
        union_area(boxes, bounds)


@pytest.mark.parametrize(
    "ratio,expected",
    [
        (0.0, "empty"),
        (nextafter(0.0, 1.0), "low_stock"),
        (nextafter(0.2, 0.0), "low_stock"),
        (0.2, "medium_stock"),
        (nextafter(0.8, 0.0), "medium_stock"),
        (0.8, "high_stock"),
        (nextafter(1.0, 0.0), "high_stock"),
        (1.0, "full"),
    ],
)
def test_stock_status_exact_boundaries(ratio, expected):
    """Use unrounded ratios at each threshold of the five-level policy."""
    assert stock_status(ratio) == expected


@pytest.mark.parametrize("ratio", [-0.01, 1.01, nan, inf, -inf])
def test_stock_status_rejects_invalid_ratios(ratio):
    """Reject out-of-range and nonfinite values."""
    with pytest.raises(ValueError, match="between 0 and 1"):
        stock_status(ratio)


@pytest.mark.parametrize(
    "ratio,status,alert",
    [
        (0.0, "empty", True),
        (0.1, "low_stock", True),
        (0.2, "medium_stock", False),
        (0.8, "high_stock", False),
        (1.0, "full", False),
    ],
)
def test_analyze_layer_reports_metrics_and_alerts(ratio, status, alert):
    """Expose consistent areas, ratios, percentages and occupancy alerts."""
    boxes = [] if ratio == 0 else [(0, 0, ratio * 10, 10)]
    result = analyze_layer("layer_1", (0, 0, 10, 10), iter(boxes))
    assert result == {
        "layer_id": "layer_1",
        "bounds": [0.0, 0.0, 10.0, 10.0],
        "layer_area": 100.0,
        "occupied_area": pytest.approx(ratio * 100),
        "occupancy_ratio": pytest.approx(ratio),
        "occupancy_percent": pytest.approx(ratio * 100),
        "status": status,
        "alert": alert,
    }
    json.dumps(result, allow_nan=False)


def test_analyze_layer_uses_union_instead_of_summed_box_areas():
    """Two overlapping objects occupy seven square units, not eight."""
    result = analyze_layer("layer_1", (0, 0, 4, 4), [(0, 0, 2, 2), (1, 1, 3, 3)])
    assert result["occupied_area"] == 7
    assert result["occupancy_ratio"] == 7 / 16


def test_analyze_layer_clips_objects_to_shelf():
    """An oversized detection cannot fill more than the shelf's entire area."""
    result = analyze_layer("layer_1", (0, 0, 1, 1), [(-2, -2, 2, 2)])
    assert result["occupancy_ratio"] == 1
    assert result["occupied_area"] == result["layer_area"]


def test_analyze_layer_corrects_only_near_full_floating_point_noise():
    """A numerical gap within tolerance is normalized to full occupancy."""
    result = analyze_layer("layer_1", (0, 0, 1, 1), [(0, 0, 1 - 5e-13, 1)])
    assert result["occupancy_ratio"] == 1
    assert result["occupied_area"] == 1
    assert result["status"] == "full"


def test_analyze_layer_preserves_meaningful_near_full_gap():
    """Do not round an actual small gap into the full status."""
    result = analyze_layer("layer_1", (0, 0, 1, 1), [(0, 0, 1 - 1e-8, 1)])
    assert result["occupancy_ratio"] < 1
    assert result["status"] == "high_stock"


@pytest.mark.parametrize("bounds", [(0, 0, 1e308, 1e308), (0, 0, 1e-300, 1e-300)])
def test_analyze_layer_rejects_overflow_or_underflow_area(bounds):
    """Finite coordinates must still yield a finite positive shelf area."""
    with pytest.raises(ValueError, match="finite and positive"):
        analyze_layer("layer_1", bounds, [])


def test_analyze_layers_preserves_ids_order_and_input():
    """Batch analysis handles populated and empty layers without mutation."""
    layers = [
        {
            "layer_id": "layer_2",
            "bounds": [0, 0, 2, 2],
            "objects": [{"bbox": [0, 0, 1, 1]}],
        },
        {"layer_id": "layer_1", "bounds": [0, 0, 2, 2], "objects": []},
    ]
    original = deepcopy(layers)
    result = analyze_layers(iter(layers))
    assert [item["layer_id"] for item in result] == ["layer_2", "layer_1"]
    assert [item["occupancy_ratio"] for item in result] == [0.25, 0.0]
    assert [item["alert"] for item in result] == [False, True]
    assert layers == original
    assert analyze_layers([]) == []
