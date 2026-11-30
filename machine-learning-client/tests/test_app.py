"""Exercise the ML HTTP API without real models or MongoDB."""

from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import mongomock
import pytest
from PIL import Image
from pymongo.errors import PyMongoError

import app as ml_app
from pipeline import NoLayersDetectedError


def image_bytes(image_format="PNG"):
    """Encode a small image so upload validation runs against real bytes."""
    buffer = BytesIO()
    Image.new("RGB", (4, 4), "white").save(buffer, format=image_format)
    return buffer.getvalue()


def upload(client, content=None, mimetype="image/png", filename="fridge.png"):
    """Send an independent multipart upload for each request."""
    return client.post(
        "/analyze",
        data={
            "image": (
                BytesIO(image_bytes() if content is None else content),
                filename,
                mimetype,
            )
        },
    )


@pytest.fixture(name="api")
def isolated_api():
    """Inject fake inference and storage while using the real Flask routes."""
    collection = mongomock.MongoClient(tz_aware=True).fridge_tracker.inventory
    pipeline = Mock()
    pipeline.analyze.return_value = {
        "counts": {"apple": 1},
        "shelves": [
            {
                "shelf_id": "S1",
                "fill_ratio": 0.1,
                "status": "low_stock",
                "detected": ["apple"],
                "missing": [],
                "alert": True,
            }
        ],
    }
    flask_app = ml_app.create_app(
        {"TESTING": True}, collection=collection, pipeline=pipeline
    )
    return SimpleNamespace(
        client=flask_app.test_client(),
        app=flask_app,
        collection=collection,
        pipeline=pipeline,
    )


@pytest.mark.parametrize(
    "image_format,mimetype",
    [("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")],
)
def test_analyze_saves_and_returns_snapshot(api, image_format, mimetype):
    """Persist successful inference and return the same shelf data as JSON."""
    content = image_bytes(image_format)
    response = upload(api.client, content, mimetype)

    assert response.status_code == 200
    body = response.get_json()
    stored = api.collection.find_one()
    assert api.collection.count_documents({}) == 1
    assert (
        body["shelves"]
        == stored["shelves"]
        == api.pipeline.analyze.return_value["shelves"]
    )
    assert body["counts"] == stored["counts"] == {"apple": 1}
    # BSON stores milliseconds, while the API timestamp retains microseconds.
    assert (
        0
        <= (
            datetime.fromisoformat(body["timestamp"]) - stored["timestamp"]
        ).total_seconds()
        < 0.001
    )
    assert "_id" not in body
    api.pipeline.analyze.assert_called_once_with(content)


def test_analyze_saves_each_success_as_a_new_snapshot(api):
    """Reuse the injected service while recording successive observations."""
    assert upload(api.client).status_code == 200
    assert upload(api.client).status_code == 200
    assert api.collection.count_documents({}) == 2
    assert api.pipeline.analyze.call_count == 2


def test_analyze_rejects_missing_file(api):
    """Reject a request without the agreed multipart image field."""
    response = api.client.post("/analyze", data={})
    assert response.status_code == 400
    assert response.get_json() == {"error": "No image uploaded"}
    api.pipeline.analyze.assert_not_called()
    assert api.collection.count_documents({}) == 0


def test_analyze_rejects_blank_filename(api):
    """Reject an empty browser file selection before inference."""
    assert upload(api.client, filename="").status_code == 400
    api.pipeline.analyze.assert_not_called()


@pytest.mark.parametrize(
    "mimetype", ["text/plain", "image/gif", "application/octet-stream"]
)
def test_analyze_rejects_unsupported_mime(api, mimetype):
    """Check the MIME allowlist before decoding the image."""
    response = upload(api.client, mimetype=mimetype)
    assert response.status_code == 400
    assert response.get_json() == {"error": "Image must be JPEG, PNG, or WebP"}
    api.pipeline.analyze.assert_not_called()
    assert api.collection.count_documents({}) == 0


@pytest.mark.parametrize("content", [b"", b"not an image", image_bytes("GIF")])
def test_analyze_checks_image_contents_before_inference(api, content):
    """A permitted MIME type does not make invalid bytes a valid image."""
    response = upload(api.client, content)
    assert response.status_code == 400
    assert "error" in response.get_json()
    api.pipeline.analyze.assert_not_called()
    assert api.collection.count_documents({}) == 0


def test_analyze_rejects_decompression_bomb(api):
    """Turn Pillow's oversized decoded-image exception into a client error."""
    with patch("app.Image.open", side_effect=Image.DecompressionBombError("too big")):
        response = upload(api.client)
    assert response.status_code == 400
    api.pipeline.analyze.assert_not_called()


def test_analyze_enforces_request_size_limit(api):
    """Return JSON for oversized multipart requests without running inference."""
    api.app.config["MAX_CONTENT_LENGTH"] = 32
    response = upload(api.client)
    assert response.status_code == 413
    assert response.get_json() == {"error": "Image is too large (max 10 MB)"}
    api.pipeline.analyze.assert_not_called()
    assert api.collection.count_documents({}) == 0


def test_analyze_no_layers_does_not_write(api):
    """Distinguish a valid image with no recognized shelf from a server error."""
    api.pipeline.analyze.side_effect = NoLayersDetectedError("No shelves detected")
    response = upload(api.client)
    assert response.status_code == 422
    assert response.get_json() == {"error": "No shelves detected"}
    assert api.collection.count_documents({}) == 0


def test_analyze_inference_failure_does_not_write(api):
    """Do not return success or expose internal details after inference fails."""
    api.pipeline.analyze.side_effect = RuntimeError("internal model error")
    response = upload(api.client)
    assert response.status_code == 500
    assert response.get_json() == {"error": "Image analysis failed"}
    assert api.collection.count_documents({}) == 0


def test_analyze_database_failure_does_not_report_success(api):
    """Return 503 if a successful inference result cannot be persisted."""
    with patch.object(
        api.collection, "insert_one", side_effect=PyMongoError("offline")
    ):
        response = upload(api.client)
    assert response.status_code == 503
    assert response.get_json() == {"error": "Database unavailable"}
    api.pipeline.analyze.assert_called_once()
    assert api.collection.count_documents({}) == 0


def test_root_reports_service(api):
    """Expose the ML service identity without executing either model."""
    response = api.client.get("/")
    assert response.status_code == 200
    assert response.get_json() == {"service": "machine-learning-client", "status": "ok"}
    api.pipeline.analyze.assert_not_called()


@pytest.mark.parametrize("reachable", [True, False])
def test_health_reports_mongo_dependency(api, reachable):
    """A failed MongoDB ping changes both health payload and HTTP status."""
    with patch.object(api.collection.database, "command") as command:
        if reachable:
            command.return_value = {"ok": 1}
        else:
            command.side_effect = PyMongoError("offline")
        response = api.client.get("/health")
    command.assert_called_once_with("ping")
    assert response.status_code == (200 if reachable else 503)
    assert response.get_json() == {
        "status": "ok" if reachable else "degraded",
        "mongodb": "ok" if reachable else "unreachable",
        "pipeline": "ready",
    }
    api.pipeline.analyze.assert_not_called()


def test_app_constructs_default_dependencies_once(api):
    """Mock default constructors so no model or real database is initialized."""
    with (
        patch("app.get_collection", return_value=api.collection) as get_collection,
        patch("app.FridgePipeline", return_value=api.pipeline) as pipeline_factory,
    ):
        flask_app = ml_app.create_app()
        assert upload(flask_app.test_client()).status_code == 200
        assert upload(flask_app.test_client()).status_code == 200
    get_collection.assert_called_once_with()
    pipeline_factory.assert_called_once_with()


def test_request_logging_excludes_health_probes(api, caplog):
    """Log analysis requests while keeping root and health probes quiet."""
    with patch.object(api.collection.database, "command", return_value={"ok": 1}):
        api.client.get("/")
        api.client.get("/health")
    assert upload(api.client).status_code == 200
    messages = [record.getMessage() for record in caplog.records]
    assert "POST /analyze -> 200" in messages
    assert not any(message.startswith("GET / ->") for message in messages)
    assert not any(message.startswith("GET /health ->") for message in messages)
