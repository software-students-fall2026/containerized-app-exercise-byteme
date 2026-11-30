"""Unit tests for LayerDetector.detect_layers with a mocked YOLO model."""

import sys
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from layer_detector import (
    DEFAULT_CONFIDENCE,
    DEFAULT_MODEL_PATH,
    IMAGE_SIZE,
    LayerDetector,
)

NAMES = {0: "layers", 1: "bottle", 2: "apple"}


@pytest.fixture(name="image_bytes")
def fixture_image_bytes():
    """Return bytes of a small valid PNG (60x90)."""
    buffer = BytesIO()
    Image.new("RGB", (60, 90), color="white").save(buffer, format="PNG")
    return buffer.getvalue()


def make_box(class_id, confidence, xyxy):
    """Fake one Ultralytics box: cls.item(), conf.item(), xyxy[0].tolist()."""
    box = MagicMock()
    box.cls.item.return_value = class_id
    box.conf.item.return_value = confidence
    box.xyxy.__getitem__.return_value.tolist.return_value = xyxy
    return box


def make_model(detections):
    """Fake a YOLO model; detections are (class_id, confidence, [x1, y1, x2, y2])."""
    result = MagicMock()
    result.names = NAMES
    result.boxes = [make_box(*detection) for detection in detections]
    model = MagicMock()
    model.predict.return_value = [result]
    return model


def test_no_boxes_returns_empty_list(image_bytes):
    """No detections gives an empty layers list, with image size still reported."""
    detector = LayerDetector(model=make_model([]))

    result = detector.detect_layers(image_bytes)

    assert result == {"image_width": 60, "image_height": 90, "layers": []}


def test_only_layer_boxes_kept(image_bytes):
    """Boxes from other classes are dropped; layer boxes keep confidence and bbox."""
    model = make_model(
        [
            (0, 0.9, [0, 0, 60, 30]),
            (1, 0.95, [5, 5, 15, 25]),
            (0, 0.8, [0, 30.5, 60, 60]),
            (2, 0.7, [20, 40, 30, 50]),
        ]
    )
    detector = LayerDetector(model=model)

    result = detector.detect_layers(image_bytes)

    assert result["layers"] == [
        {"confidence": 0.9, "bbox": [0.0, 0.0, 60.0, 30.0]},
        {"confidence": 0.8, "bbox": [0.0, 30.5, 60.0, 60.0]},
    ]
    assert all(
        isinstance(v, float) for layer in result["layers"] for v in layer["bbox"]
    )


def test_only_other_classes_returns_empty_list(image_bytes):
    """If YOLO find objects but no layers, the layers list is empty."""
    detector = LayerDetector(model=make_model([(1, 0.9, [1, 1, 5, 5])]))

    assert not detector.detect_layers(image_bytes)["layers"]


def test_predict_arguments(image_bytes):
    """The confidence and image size are passed to YOLO."""
    model = make_model([])
    detector = LayerDetector(model=model)

    detector.detect_layers(image_bytes, confidence=0.4)

    args, kwargs = model.predict.call_args
    assert isinstance(args[0], Image.Image)
    assert args[0].mode == "RGB"
    assert kwargs == {"conf": 0.4, "imgsz": IMAGE_SIZE, "verbose": False}


def test_default_confidence(image_bytes):
    """Without a confidence argument, the module default is used."""
    model = make_model([])
    LayerDetector(model=model).detect_layers(image_bytes)

    assert model.predict.call_args.kwargs["conf"] == DEFAULT_CONFIDENCE


@pytest.mark.parametrize("confidence", [-0.1, 1.5])
def test_invalid_confidence_raises(image_bytes, confidence):
    """An out-of-range confidence is rejected before the model runs."""
    model = make_model([])
    detector = LayerDetector(model=model)

    with pytest.raises(ValueError, match="between 0 and 1"):
        detector.detect_layers(image_bytes, confidence=confidence)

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
    detector = LayerDetector(model=model)

    with pytest.raises(ValueError, match=message):
        detector.detect_layers(bad_bytes)

    model.predict.assert_not_called()


def test_default_model_loads_trained_weights():
    """Without model=..., YOLO is built from the trained weights path."""
    fake_ultralytics = MagicMock()

    with patch.dict(sys.modules, {"ultralytics": fake_ultralytics}):
        detector = LayerDetector()

    fake_ultralytics.YOLO.assert_called_once_with(str(DEFAULT_MODEL_PATH))
    assert detector.model is fake_ultralytics.YOLO.return_value
