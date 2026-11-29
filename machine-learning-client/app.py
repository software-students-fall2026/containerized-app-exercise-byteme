"""Flask API for refrigerator inventory analysis."""

import logging
from io import BytesIO

from flask import Flask, jsonify, request
from PIL import Image
from pymongo.errors import PyMongoError

from db import get_collection, save_record
from pipeline import FridgePipeline, NoLayersDetectedError


MAX_UPLOAD_BYTES = 10 * 1024 * 1024

ALLOWED_IMAGE_TYPES = {
    "image/jpg",
    "image/jpeg",
    "image/png",
    "image/webp",
}

ALLOWED_IMAGE_FORMATS = {
    "JPEG",
    "PNG",
    "WEBP",
}


def validate_image(image_bytes):
    """Validate that the uploaded bytes contain a supported image."""
    if not image_bytes:
        raise ValueError("Image data cannot be empty")

    try:
        with Image.open(BytesIO(image_bytes)) as image:
            if image.format not in ALLOWED_IMAGE_FORMATS:
                raise ValueError("Unsupported image format")

            image.verify()

        with Image.open(BytesIO(image_bytes)) as image:
            image.load()

    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid or unsupported image data") from exc


def check_mongo(collection):
    """Check whether the MongoDB service is reachable."""
    try:
        collection.database.command("ping")
        return "ok"
    except PyMongoError:
        return "unreachable"


def create_app(config=None, collection=None, pipeline=None):
    """Create the ML Flask application with injectable dependencies."""
    app = Flask(__name__)

    app.config.update(
        MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
    )

    if config:
        app.config.update(config)

    app.logger.setLevel(logging.INFO)

    # Initialize dependencies once during application startup.
    if collection is None:
        collection = get_collection()

    if pipeline is None:
        pipeline = FridgePipeline()

    @app.errorhandler(413)
    def too_large(_error):
        """Return a JSON response for oversized requests."""
        return jsonify({"error": "Image is too large (max 10 MB)"}), 413

    @app.after_request
    def log_request(response):
        """Log incoming analysis requests."""
        if request.path not in ("/", "/health"):
            app.logger.info(
                "%s %s -> %s",
                request.method,
                request.path,
                response.status_code,
            )

        return response

    @app.route("/", methods=["GET"])
    def index():
        """Report that the ML service is running."""
        return jsonify(
            {
                "service": "machine-learning-client",
                "status": "ok",
            }
        )

    @app.route("/health", methods=["GET"])
    def health():
        """Report ML service and MongoDB health."""
        mongo_status = check_mongo(collection)
        healthy = mongo_status == "ok"

        return (
            jsonify(
                {
                    "status": "ok" if healthy else "degraded",
                    "mongodb": mongo_status,
                    "pipeline": "ready",
                }
            ),
            200 if healthy else 503,
        )

    @app.route("/analyze", methods=["POST"])
    def analyze():  # pylint: disable=too-many-return-statements
        """Analyze an uploaded refrigerator image and save its results."""
        image = request.files.get("image")

        if image is None or not image.filename:
            return jsonify({"error": "No image uploaded"}), 400

        if image.mimetype not in ALLOWED_IMAGE_TYPES:
            return (
                jsonify({"error": "Image must be JPEG, PNG, or WebP"}),
                400,
            )

        image_bytes = image.read()

        # Validate user input before executing the ML pipeline.
        try:
            validate_image(image_bytes)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400

        # Execute Modules 1, 2 and 3.
        try:
            result = pipeline.analyze(image_bytes)

        except NoLayersDetectedError as exc:
            return jsonify({"error": str(exc)}), 422

        except Exception:  # pylint: disable=broad-exception-caught
            app.logger.exception("ML pipeline execution failed")
            return jsonify({"error": "Image analysis failed"}), 500

        # Persist the API-compatible inventory snapshot.
        try:
            record = save_record(
                collection,
                counts=result["counts"],
                shelves=result["shelves"],
            )

        except PyMongoError:
            app.logger.exception("Could not save inventory snapshot")
            return (
                jsonify({"error": "Database unavailable"}),
                503,
            )

        return jsonify(record), 200

    return app


if __name__ == "__main__":
    create_app().run(
        host="0.0.0.0",
        port=5001,
        debug=False,
    )
