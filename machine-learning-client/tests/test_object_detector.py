"""Unit tests for ShelfDetector.detect_objects with a mocked YOLO model.

No real weights are loaded, so they will run fast in CI.
"""

from io import BytesIO
from unittest.mock import MagicMock

import pytest
from PIL import Image

from detector import ShelfDetector

NAMES = {0: "bottle", 1: "orange", 2: "apple"}


@pytest.fixture(name="image_bytes")
def fixture_image_bytes():
    """Return bytes of a small valid PNG (40x30)."""
    buffer = BytesIO()
    Image.new("RGB", (40, 30), color="white").save(buffer, format="PNG")
    return buffer.getvalue()


def make_box(class_id, confidence, xyxy):
    """Fake one Ultralytics box: cls.item(), conf.item(), xyxy[0].tolist()."""
    box = MagicMock()
    box.cls.item.return_value = class_id
    box.conf.item.return_value = confidence
    box.xyxy.__getitem__.return_value.tolist.return_value = xyxy
    return box


def make_model(detections):
    """Fake a YOLO model; detections are (class_id, confidence, [x1, y1, x2, y2]).
    Like the real model, predict() drops boxes below the ``conf`` it is given.
    """

    def fake_predict(_image, conf=0.25, **_kwargs):
        result = MagicMock()
        result.names = NAMES
        result.boxes = [make_box(*d) for d in detections if d[1] >= conf]
        return [result]

    model = MagicMock()
    model.predict.side_effect = fake_predict
    return model


def test_no_boxes_returns_empty_list(image_bytes):
    """No detections gives empty objects list, with image size still reported."""

    detector = ShelfDetector(model=make_model([]))

    result = detector.detect_objects(image_bytes)
    assert result == {"image_width": 40, "image_height": 30, "objects": []}


def test_n_boxes_returns_each_object(image_bytes):
    """Each box becomes one object with class, confidence, and bbox, in order."""
    model = make_model(
        [
            (0, 0.9, [1, 2, 10, 20]),
            (1, 0.75, [5.5, 6.5, 15.5, 25.5]),
            (2, 0.6, [0, 0, 40, 30]),
        ]
    )
    detector = ShelfDetector(model=model)

    result = detector.detect_objects(image_bytes)

    assert result["objects"] == [
        {"class": "bottle", "confidence": 0.9, "bbox": [1.0, 2.0, 10.0, 20.0]},
        {"class": "orange", "confidence": 0.75, "bbox": [5.5, 6.5, 15.5, 25.5]},
        {"class": "apple", "confidence": 0.6, "bbox": [0.0, 0.0, 40.0, 30.0]},
    ]
    assert all(isinstance(v, float) for obj in result["objects"] for v in obj["bbox"])
    model.predict.assert_called_once()


def test_low_confidence_boxes_filtered(image_bytes):
    """The threshold is passed to YOLO, and the boxes below it are left out."""
    model = make_model(
        [
            (0, 0.9, [1, 1, 2, 2]),
            (1, 0.49, [1, 1, 2, 2]),
            (2, 0.5, [1, 1, 2, 2]),
            (0, 0.05, [1, 1, 2, 2]),
        ]
    )
    detector = ShelfDetector(model=model)

    result = detector.detect_objects(image_bytes, confidence=0.5)

    assert model.predict.call_args.kwargs["conf"] == 0.5
    assert [(o["class"], o["confidence"]) for o in result["objects"]] == [
        ("bottle", 0.9),
        ("apple", 0.5),
    ]


def test_default_confidence_is_passed(image_bytes):
    """Without a confidence argument, the 0.10 default is passed to YOLO."""
    model = make_model([(0, 0.12, [1, 1, 2, 2]), (1, 0.05, [1, 1, 2, 2])])
    detector = ShelfDetector(model=model)

    result = detector.detect_objects(image_bytes)

    assert model.predict.call_args.kwargs["conf"] == 0.10
    assert [o["class"] for o in result["objects"]] == ["bottle"]


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_invalid_confidence_raises(image_bytes, confidence):
    """An out-of-range confidence is rejected before the model runs."""
    model = make_model([])
    detector = ShelfDetector(model=model)

    with pytest.raises(ValueError, match="between 0 and 1"):
        detector.detect_objects(image_bytes, confidence=confidence)

    model.predict.assert_not_called()


@pytest.mark.parametrize(
    "bad_bytes, message",
    [
        (b"", "cannot be empty"),
        (b"not an image", "Invalid image"),
    ],
)
def test_bad_image_raises(bad_bytes, message):
    """Empty or non-image data raises ValueError before the model runs."""
    model = make_model([])
    detector = ShelfDetector(model=model)

    with pytest.raises(ValueError, match=message):
        detector.detect_objects(bad_bytes)

    model.predict.assert_not_called()
