"""Run local HTTP integration checks against the ML Flask service."""

import json
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4
from datetime import datetime

from db import get_collection, get_latest

BASE_DIR = Path(__file__).resolve().parent

IMAGE_PATH = BASE_DIR / "fixtures/refrigerator_sample.jpg"

OUTPUT_PATH = BASE_DIR / "outputs/ml_api_result.json"

BASE_URL = "http://localhost:5001"

TIMEOUT = 60

VALID_STATUSES = {
    "empty",
    "low_stock",
    "medium_stock",
    "high_stock",
    "full",
}


def send_request(path, method="GET", data=None, headers=None):
    """Send an HTTP request and return its status and JSON response."""
    req = Request(
        f"{BASE_URL}{path}",
        data=data,
        headers=headers or {},
        method=method,
    )

    try:
        with urlopen(req, timeout=TIMEOUT) as response:
            return response.status, json.loads(response.read())

    except HTTPError as exc:
        return exc.code, json.loads(exc.read())


def upload_image(
    image_bytes,
    filename="refrigerator_sample.jpg",
    mimetype="image/jpeg",
):
    """Upload an image using multipart form data."""
    boundary = uuid4().hex

    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; '
        f'filename="{filename}"\r\n'
        f"Content-Type: {mimetype}\r\n\r\n"
    ).encode("utf-8")

    body += image_bytes
    body += f"\r\n--{boundary}--\r\n".encode("utf-8")

    return send_request(
        "/analyze",
        method="POST",
        data=body,
        headers={
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )


def validate_inventory(record):
    """Validate the returned inventory data contract."""
    assert "timestamp" in record
    assert isinstance(record["counts"], dict)
    assert isinstance(record["shelves"], list)
    assert record["shelves"]

    for index, shelf in enumerate(record["shelves"], start=1):
        assert shelf["shelf_id"] == f"S{index}"
        assert 0 <= shelf["fill_ratio"] <= 1
        assert shelf["status"] in VALID_STATUSES
        assert isinstance(shelf["detected"], list)
        assert isinstance(shelf["missing"], list)

        assert shelf["alert"] == (shelf["status"] in {"empty", "low_stock"})

    assert "refrigerator" not in record["counts"]

    json.dumps(record, allow_nan=False)


def test_service():
    """Check the root endpoint."""
    status, body = send_request("/")

    assert status == 200, body
    assert body["status"] == "ok"

    print("PASS: GET /")


def test_health():
    """Check ML service and database health."""
    status, body = send_request("/health")

    assert status == 200, body
    assert body["mongodb"] == "ok"
    assert body["pipeline"] == "ready"

    print("PASS: GET /health")


def test_valid_image():
    """Upload a real refrigerator image and validate the response."""
    image_bytes = IMAGE_PATH.read_bytes()

    start = perf_counter()

    status, body = upload_image(image_bytes)

    elapsed = perf_counter() - start

    assert status == 200, body

    validate_inventory(body)

    print("PASS: POST /analyze with valid image")
    print(f"HTTP request time: {elapsed:.3f}s")
    print(f"Within Web App timeout: {elapsed < 30}")

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", encoding="utf-8") as file:
        json.dump(body, file, indent=2, allow_nan=False)

    return body


def test_database(collection, response):
    """Verify that the returned snapshot was persisted."""
    stored = get_latest(collection)

    assert stored is not None
    assert datetime.fromisoformat(stored["timestamp"]).isoformat(
        timespec="milliseconds"
    ) == datetime.fromisoformat(response["timestamp"]).isoformat(
        timespec="milliseconds"
    )
    assert stored["counts"] == response["counts"]
    assert stored["shelves"] == response["shelves"]

    print("PASS: MongoDB persistence")


def test_missing_image():
    """Reject requests without an image."""
    status, body = send_request(
        "/analyze",
        method="POST",
        data=b"",
    )

    assert status == 400, body

    print("PASS: Missing image rejected")


def test_unsupported_type():
    """Reject unsupported MIME types."""
    status, body = upload_image(
        b"example text",
        filename="test.txt",
        mimetype="text/plain",
    )

    assert status == 400, body

    print("PASS: Unsupported MIME type rejected")


def test_invalid_image():
    """Reject invalid image data."""
    status, body = upload_image(
        b"This is not a real image",
    )

    assert status == 400, body

    print("PASS: Invalid image rejected")


def test_oversized_image():
    """Reject requests exceeding the upload limit."""
    oversized_data = b"x" * (10 * 1024 * 1024 + 1)

    status, body = upload_image(oversized_data)

    assert status == 413, body

    print("PASS: Oversized image rejected")


def print_summary(result):
    """Display the final inventory analysis."""
    print("\n========== INVENTORY SUMMARY ==========")

    print("Timestamp:", result["timestamp"])
    print("Counts:", result["counts"])

    for shelf in result["shelves"]:
        print(
            f"{shelf['shelf_id']}: "
            f"{shelf['fill_ratio']:.2%}, "
            f"{shelf['status']}, "
            f"alert={shelf['alert']}"
        )


def main():
    """Execute all local API integration checks."""
    collection = get_collection()

    try:
        initial_count = collection.count_documents({})

        test_service()
        test_health()

        result = test_valid_image()

        test_database(collection, result)

        test_missing_image()
        test_unsupported_type()
        test_invalid_image()
        test_oversized_image()

        final_count = collection.count_documents({})

        # Only the valid analysis should create a snapshot.
        assert final_count == initial_count + 1

        print("PASS: Failed requests did not create snapshots")

        print_summary(result)

        print("\n========== TEST SUMMARY ==========")
        print("All API integration checks passed.")
        print(f"Result saved to: {OUTPUT_PATH}")

    finally:
        collection.database.client.close()


if __name__ == "__main__":
    main()
