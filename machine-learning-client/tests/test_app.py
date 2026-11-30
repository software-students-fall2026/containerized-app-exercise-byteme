"""Tests for the ML Flask API, with a fake pipeline and a fake MongoDB."""

from io import BytesIO
from unittest.mock import MagicMock, patch

import mongomock
import pytest
from PIL import Image
from pymongo.errors import PyMongoError


from app import check_mongo, create_app, validate_image
from pipeline import NoLayersDetectedError

PAYLOAD = {
    "counts": {"milk": 1},
    "shelves": [
        {
            "shelf_id": "S1",
            "fill_ratio": 0.4,
            "status": "medium_stock",
            "detected": ["milk"],
            "missing": [],
            "alert": False,
        }
    ],
}


def image_file(fmt="PNG"):
    """Return bytes of a tiny image in the given format."""
    buffer = BytesIO()
    Image.new("RGB", (4, 4), color="white").save(buffer, format=fmt)
    return buffer.getvalue()


def make_client(collection=None, pipeline=None, config=None):
    """Create a test client with injected (fake) dependencies."""
    if collection is None:
        collection = mongomock.MongoClient(tz_aware=True).snack_tracker.inventory
    if pipeline is None:
        pipeline = MagicMock()
        pipeline.analyze.return_value = PAYLOAD
    app = create_app(config=config, collection=collection, pipeline=pipeline)
    return app.test_client()


def upload(client, data, filename="fridge.png", mimetype="image/png"):
    """POST an image to /analyze."""
    return client.post(
        "/analyze",
        data={"image": (BytesIO(data), filename, mimetype)},
        content_type="multipart/form-data",
    )


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_validate_image_accepts_supported_format(fmt):
    """PNG, JPEG, and WebP images pass validation."""
    validate_image(image_file(fmt))


@pytest.mark.parametrize(
    "data, message",
    [
        (b"", "cannot be empty"),
        (b"not an image", "Invalid or unsupported"),
        (image_file("GIF"), "Invalid or unsupported"),
    ],
)
def test_validate_image_rejects_bad_data(data, message):
    """Empty data, non-images and unsupported formats are rejected."""
    with pytest.raises(ValueError, match=message):
        validate_image(data)


def test_check_mongo_ok_and_unreachable():
    """A successful ping is ok; a database error is unreachable."""
    healthy = MagicMock()
    broken = MagicMock()
    broken.database.command.side_effect = PyMongoError("down")

    assert check_mongo(healthy) == "ok"
    assert check_mongo(broken) == "unreachable"


def test_index():
    """The root route reports the service is running."""
    response = make_client().get("/")

    assert response.status_code == 200
    assert response.get_json() == {
        "service": "machine-learning-client",
        "status": "ok",
    }


def test_health_ok():
    """Health is 200 when MongoDB answers."""
    response = make_client(collection=MagicMock()).get("/health")

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ok",
        "mongodb": "ok",
        "pipeline": "ready",
    }


def test_health_degraded():
    """Health is 503 when MongoDB is unreachable."""
    collection = MagicMock()
    collection.database.command.side_effect = PyMongoError("down")

    response = make_client(collection=collection).get("/health")

    assert response.status_code == 503
    assert response.get_json()["status"] == "degraded"


def test_analyze_success_saves_record():
    """A valid image is analyzed, saved to MongoDB and returned."""
    collection = mongomock.MongoClient(tz_aware=True).snack_tracker.inventory
    pipeline = MagicMock()
    pipeline.analyze.return_value = PAYLOAD
    data = image_file()

    response = upload(make_client(collection, pipeline), data)

    assert response.status_code == 200
    body = response.get_json()
    assert body["shelves"] == PAYLOAD["shelves"]
    assert body["counts"] == PAYLOAD["counts"]
    assert "timestamp" in body
    pipeline.analyze.assert_called_once_with(data)
    assert collection.count_documents({}) == 1


def test_analyze_without_image():
    """A request with no image field is rejected."""
    response = make_client().post("/analyze", data={})

    assert response.status_code == 400
    assert response.get_json() == {"error": "No image uploaded"}


def test_analyze_empty_filename():
    """A file field with no filename is treated as no upload."""
    response = upload(make_client(), image_file(), filename="")

    assert response.status_code == 400


def test_analyze_wrong_type():
    """Only JPEG, PNG, and WebP uploads are accepted."""
    response = upload(make_client(), b"GIF89a", "a.gif", "image/gif")

    assert response.status_code == 400
    assert "JPEG, PNG, or WebP" in response.get_json()["error"]


def test_analyze_invalid_image_skips_pipeline():
    """Bad image data is rejected before the pipeline runs."""
    pipeline = MagicMock()

    response = upload(make_client(pipeline=pipeline), b"not an image")

    assert response.status_code == 400
    pipeline.analyze.assert_not_called()


def test_analyze_no_layers():
    """An image with no detected shelves returns 422."""
    pipeline = MagicMock()
    pipeline.analyze.side_effect = NoLayersDetectedError("No layers")

    response = upload(make_client(pipeline=pipeline), image_file())

    assert response.status_code == 422
    assert response.get_json() == {"error": "No layers"}


def test_analyze_pipeline_failure():
    """An unexpected pipeline error returns 500 without leaking details."""
    pipeline = MagicMock()
    pipeline.analyze.side_effect = RuntimeError("secret detail")

    response = upload(make_client(pipeline=pipeline), image_file())

    assert response.status_code == 500
    assert response.get_json() == {"error": "Image analysis failed"}


def test_analyze_database_unavailable():
    """If the result cannot be saved, the API returns 503."""
    collection = MagicMock()
    collection.insert_one.side_effect = PyMongoError("down")

    response = upload(make_client(collection=collection), image_file())

    assert response.status_code == 503
    assert response.get_json() == {"error": "Database unavailable"}


def test_analyze_too_large():
    """Uploads over the size limit get a JSON 413 error."""
    client = make_client(config={"MAX_CONTENT_LENGTH": 10})

    response = upload(client, image_file())

    assert response.status_code == 413
    assert "too large" in response.get_json()["error"]


def test_default_dependencies_are_created():
    """Without injected dependencies, the real collection and pipeline are built."""
    with patch("app.get_collection") as get_collection, patch(
        "app.FridgePipeline"
    ) as pipeline_class:
        create_app()

    get_collection.assert_called_once_with()
    pipeline_class.assert_called_once_with()
