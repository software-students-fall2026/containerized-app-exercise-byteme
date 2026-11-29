"""Smoke test: check /health, /api/inventory and /upload on a running server."""

import argparse
import sys

import requests

TIMEOUT_SEC = 35


def check_health(base_url):
    """Check that /health says the app, MongoDB and ML client are all good."""
    response = requests.get(f"{base_url}/health", timeout=TIMEOUT_SEC)
    body = response.json()
    assert response.status_code == 200, f"status {response.status_code}: {body}"
    assert body.get("status") == "ok", f"unexpected body: {body}"
    return body


def check_inventory(base_url):
    """Check that /api/inventory returns the chart data shape."""
    response = requests.get(f"{base_url}/api/inventory", timeout=TIMEOUT_SEC)
    assert response.status_code == 200, f"status {response.status_code}"
    body = response.json()
    for key in ("history", "current", "low_stock", "shelves", "fill_history", "alerts"):
        assert key in body, f"missing key: {key}"
    assert {"labels", "datasets"} <= body["history"].keys(), "bad history shape"
    assert {"labels", "data"} <= body["current"].keys(), "bad current shape"
    return f"{len(body['shelves'])} shelf(s), {len(body['alerts'])} alert(s)"


def check_upload(base_url, image_path):
    """Check that /upload accepts an image and returns shelf statuses."""
    with open(image_path, "rb") as f:
        response = requests.post(
            f"{base_url}/upload",
            files={"image": (image_path, f, "image/jpeg")},
            timeout=TIMEOUT_SEC,
        )
    assert (
        response.status_code == 200
    ), f"status {response.status_code}: {response.text}"
    body = response.json()
    shelves = body.get("shelves")
    assert isinstance(shelves, list) and shelves, f"no shelves in response: {body}"
    for shelf in shelves:
        assert shelf.get("shelf_id"), f"shelf without shelf_id: {shelf}"
        assert shelf.get("status"), f"shelf without status: {shelf}"
    return ", ".join(f"{s['shelf_id']}={s['status']}" for s in shelves)


def main():
    """Run all checks and return a process exit code (0 = all passed)."""
    parser = argparse.ArgumentParser()
    parser.add_argument("base_url", nargs="?", default="http://localhost:5050")
    parser.add_argument("--image", default="sample.jpg")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    checks = [
        ("GET  /health", lambda: check_health(base_url)),
        ("GET  /api/inventory", lambda: check_inventory(base_url)),
        ("POST /upload", lambda: check_upload(base_url, args.image)),
    ]

    failures = 0
    for name, check in checks:
        try:
            detail = check()
            print(f"PASS {name} {detail}")
        except (AssertionError, requests.RequestException, ValueError, OSError) as exc:
            failures = failures + 1
            print(f"FAIL {name} {exc}")

    print(f"\n{len(checks) - failures}/{len(checks)} checks passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
