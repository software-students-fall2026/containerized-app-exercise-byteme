"""Shared fake Ultralytics objects for detector tests (no real YOLO needed)."""

from unittest.mock import MagicMock


def make_box(class_id, confidence, xyxy):
    """Fake one Ultralytics box: cls.item(), conf.item(), xyxy[0].tolist()."""
    box = MagicMock()
    box.cls.item.return_value = class_id
    box.conf.item.return_value = confidence
    box.xyxy.__getitem__.return_value.tolist.return_value = xyxy
    return box
