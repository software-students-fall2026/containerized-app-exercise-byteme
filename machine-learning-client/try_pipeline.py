"""Locally verify the production refrigerator analysis pipeline."""

import json
from pathlib import Path
from time import perf_counter

from pipeline import FridgePipeline, NoLayersDetectedError


BASE_DIR = Path(__file__).resolve().parent
IMAGE_PATH = BASE_DIR / "fixtures/refrigerator_sample.jpg"
OUTPUT_PATH = BASE_DIR / "outputs/pipeline_result.json"

VALID_STATUSES = {
    "empty",
    "low_stock",
    "medium_stock",
    "high_stock",
    "full",
}


def validate_result(result):
    """Check whether the result follows the web API data contract."""
    assert isinstance(result["counts"], dict)
    assert isinstance(result["shelves"], list)
    assert result["shelves"]

    required_fields = {
        "shelf_id",
        "fill_ratio",
        "status",
        "detected",
        "missing",
        "alert",
    }

    for index, shelf in enumerate(result["shelves"], start=1):
        assert required_fields <= shelf.keys()
        assert shelf["shelf_id"] == f"S{index}"
        assert 0 <= shelf["fill_ratio"] <= 1
        assert shelf["status"] in VALID_STATUSES
        assert isinstance(shelf["detected"], list)
        assert isinstance(shelf["missing"], list)
        assert isinstance(shelf["alert"], bool)

        assert shelf["alert"] == (shelf["status"] in {"empty", "low_stock"})

    assert "refrigerator" not in result["counts"]

    for count in result["counts"].values():
        assert isinstance(count, int)
        assert count > 0

    # Verify that the entire result is JSON-compatible.
    json.dumps(result, allow_nan=False)


def print_summary(result):
    """Display shelf occupancy and alert information."""
    print("\n========== INVENTORY SUMMARY ==========")

    print("\nObject counts:")

    for name, count in sorted(result["counts"].items()):
        print(f"  {name}: {count}")

    print("\nShelf analysis:")

    for shelf in result["shelves"]:
        print(f"\n  Shelf: {shelf['shelf_id']}")
        print(f"  Fill ratio: {shelf['fill_ratio']:.2%}")
        print(f"  Status: {shelf['status']}")
        print(f"  Detected: {shelf['detected']}")
        print(f"  Missing: {shelf['missing']}")
        print(f"  Alert: {shelf['alert']}")


def main():
    """Run and validate the production pipeline twice."""
    image_bytes = IMAGE_PATH.read_bytes()

    print(f"Input image: {IMAGE_PATH}")

    # Measure model initialization separately.
    start = perf_counter()

    pipeline = FridgePipeline()

    initialization_time = perf_counter() - start

    print(f"Initialization time: {initialization_time:.3f}s")

    # First inference.
    print("\n========== FIRST INFERENCE ==========")

    start = perf_counter()

    first_result = pipeline.analyze(image_bytes)

    first_time = perf_counter() - start

    validate_result(first_result)

    print(f"First inference: {first_time:.3f}s")
    print("Data contract validation passed.")

    # Second inference using the same models.
    print("\n========== SECOND INFERENCE ==========")

    start = perf_counter()

    second_result = pipeline.analyze(image_bytes)

    second_time = perf_counter() - start

    validate_result(second_result)

    print(f"Second inference: {second_time:.3f}s")
    print("Data contract validation passed.")

    # Check repeated inference consistency.
    print(
        "Repeated inference results identical:",
        first_result == second_result,
    )

    # Save the final API-compatible result.
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", encoding="utf-8") as file:
        json.dump(second_result, file, indent=2, allow_nan=False)

    print_summary(second_result)

    print("\n========== PERFORMANCE SUMMARY ==========")

    print(f"Model initialization: {initialization_time:.3f}s")
    print(f"First inference: {first_time:.3f}s")
    print(f"Second inference: {second_time:.3f}s")
    print("Web request timeout: 30s")

    print(
        "Both inference calls within timeout:",
        max(first_time, second_time) < 30,
    )

    print(f"\nResult saved to: {OUTPUT_PATH}")
    print("All pipeline validation checks passed.")


if __name__ == "__main__":
    try:
        main()
    except NoLayersDetectedError as error:
        raise SystemExit(f"Layer detection failed: {error}") from error
