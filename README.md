# Fridge Inventory Tracker

[![ML Client CI](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/ml-client-ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/ml-client-ci.yml)
[![Web App CI](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/web-app-ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/web-app-ci.yml)
[![Lint](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/lint.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/lint.yml)

Fridge Inventory Tracker uses photos to help users monitor fridge shelves. The web interface supports camera capture, image uploads, the latest analyzed photo, shelf fill levels, history charts, and missing-item alerts. Python ML modules detect objects and refrigerator layers and calculate occupied shelf area.

The complete upload-to-database system is still being integrated. The dashboard can currently be used with the included demo seed data; live photo analysis requires the ML HTTP service described below.

## Team

- [Tracy](https://github.com/TracyWang0904): web backend and web Dockerfile
- [Emma](https://github.com/emma6594): camera interface, dashboard, and chart formatting
- [Uuree](https://github.com/Uuriii1003): database helpers, CI, seed data, and documentation
- [Jingjing](https://github.com/JingjingWang129): object detection, ML pipeline, and container integration

## Current Progress

Implemented:

- Flask dashboard, camera/upload page, inventory API, latest-photo endpoint, and dependency health checks
- Shelf status, missing-item display, fill-history chart, and browser error handling
- JPEG, PNG, and WebP upload filtering, a 10 MB request limit, and ML timeout/error responses
- MongoDB snapshot helpers supporting counts, shelves, or both, with UTC timestamps
- Repeatable historical shelf seed data and mocked database tests
- YOLO object detection, a trained refrigerator-layer detector, object-to-layer assignment, and rectangle union-area occupancy calculations
- Separate Python 3.12 web and ML workflows with formatting, linting, tests, and an 80% coverage gate for their listed modules
- Web app Dockerfile

Remaining integration work:

- ML Flask service exposing `POST /analyze` and connecting the pipeline to MongoDB
- Mapping ML `layer_id` / `occupancy_ratio` output to API `shelf_id` / `fill_ratio`
- Expected-item comparison to generate missing-item results from actual detections
- Agreement on shelf status thresholds and configuration
- ML Dockerfile, Docker Compose configuration.
- ML Docker build check and full three-service integration verification
- Extending ML lint/coverage targets and tests to the newer occupancy, layer detection, and assignment modules

## Architecture

The intended deployment has three containers:

1. **web-app:** Flask, pymongo, and Chart.js; accepts images and displays MongoDB results.
2. **machine-learning-client:** planned Flask service combining detection, shelf analysis, missing-item comparison, and snapshot persistence.
3. **mongodb:** official MongoDB image storing inventory and the latest uploaded photo.

```text
Browser camera / image upload
              |
              v
      Web app POST /upload
              |
              v
   ML POST /analyze (pending)
              |
              v
Object/layer detection -> shelf analysis -> MongoDB
                                              |
                                              v
                                  Web GET /api/inventory
                                              |
                                              v
                                          Dashboard
```

The current repository has a web Dockerfile but no ML Dockerfile or Compose file. `docker compose up --build` is therefore not a working startup command for this checkout.

## Analysis and Shelf Status

The object detector uses YOLO11m by default to identify common object categories rather than specific snack brands. The layer detector uses a separate trained refrigerator-layer model. The standalone pipeline assigns objects to detected layers and divides the union area of clipped object boxes by the layer area. Overlapping object boxes are counted once in that area calculation.

This measures two-dimensional image coverage, not physical fridge volume.

The current `occupancy.py` rules are:

| Status | Occupancy ratio |
| --- | --- |
| `empty` | Exactly 0 |
| `low_stock` | Greater than 0 and below 0.20 |
| `medium_stock` | 0.20 to below 0.80 |
| `high_stock` | 0.80 to below 1 |
| `full` | Exactly 1 |

These rules differ from the updated team plan and seed examples, which use `empty` below 0.10, `low_stock` below 0.35, and `in_stock` otherwise, with `unknown` for uncertain observations. The seed script supplies example statuses; the database writer does not calculate them. A single status policy still needs to be agreed and applied across the pipeline and demo data.

The web API creates alerts for shelves marked `empty` or `low_stock`, and for any nonempty `missing` list. It displays supplied missing-item results; automatic expected-item comparison is not yet connected to the ML pipeline.

## Requirements

- Python 3.12
- Pipenv
- Docker for the MongoDB container
- A browser with camera permission, or a local image file

Camera access requires localhost or HTTPS. The dashboard loads Chart.js from a CDN, so chart rendering requires access to that CDN.

## Run the Dashboard with Demo Data

Clone the repository and install the ML dependencies, including the seed tools:

```bash
git clone https://github.com/software-students-fall2026/containerized-app-exercise-byteme.git
cd containerized-app-exercise-byteme
cd machine-learning-client
pipenv --python 3.12
pipenv sync --dev
cd ..
```

Start MongoDB from the repository root:

```bash
docker run --name shelf-mongodb \
  -p 127.0.0.1:27017:27017 \
  -v shelf-mongo-data:/data/db \
  -d mongo
```

For a previously created, stopped container, use `docker start shelf-mongodb` instead. The named volume preserves database data between runs.

In the same terminal, configure the local addresses and insert demo snapshots:

```bash
export MONGO_URI="mongodb://localhost:27017"
export MONGO_DB_NAME="snack_tracker"
export ML_CLIENT_URL="http://localhost:5001"
cd machine-learning-client
pipenv run python seed.py
cd ../web-app
pipenv --python 3.12
pipenv sync --dev
pipenv run flask --app app:create_app run --port 5050
```

Open [http://localhost:5050](http://localhost:5050). Stop the web server with `Ctrl+C`; stop MongoDB separately with `docker stop shelf-mongodb`.

With no ML service running, the seeded dashboard remains usable, `/health` reports degraded status, and image analysis returns an ML connection error. Seed data does not include a photo, so the latest-photo card appears only after an analyzed upload has been saved.

### Repeatable Demo Seed Data

`machine-learning-client/seed.py` adds three snapshots dated **November 28, 2026 at 09:00, 10:00, and 11:00 UTC**. They demonstrate shelf history, normal/low/empty/unknown states, and missing items.

The script uses stable IDs and insert-only upserts. Repeated runs add no duplicate demo snapshots and do not replace existing demo snapshots or delete real inventory. If newer real records exist, those remain the latest dashboard snapshot.

To seed again, run from `machine-learning-client`:

```bash
MONGO_URI="mongodb://localhost:27017" pipenv run python seed.py
```

## Configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `MONGO_URI` | MongoDB connection address used by both subsystems | `mongodb://mongodb:27017` |
| `MONGO_DB_NAME` | Web app database name | `snack_tracker` |
| `ML_CLIENT_URL` | Base URL used by the web app to contact the ML service | `http://ml-client:5001` |

The default hostnames are intended for a shared container network. Use localhost addresses when running the Python applications directly on your computer.

The ML database helper and seed script currently use the fixed database `snack_tracker` and collection `inventory`; `MONGO_DB_NAME` only configures the web app. Keep the web app pointed at `snack_tracker` when using these helpers.

### Environment example

Copy the example from the repository root:

```bash
cp .env.example .env
```

Load the values into your terminal before starting a service:

```bash
set -a
source .env
set +a
```

Repeat these commands in each terminal used to start a service.
The application does not automatically load `.env`.

The example uses localhost addresses. For Docker, use service names
matching the Compose configuration. Keep `MONGO_DB_NAME=snack_tracker`
because the ML database helper currently uses that database directly.

Do not commit `.env` or put real credentials in `.env.example`.

## Inventory Data Contract

A shelf snapshot in `snack_tracker.inventory` contains a UTC datetime and shelf records:

```python
{
    "timestamp": datetime.now(timezone.utc),
    "shelves": [
        {
            "shelf_id": "S1",
            "fill_ratio": 0.42,
            "status": "in_stock",
            "detected": ["apple", "bottle"],
            "missing": ["banana"],
        }
    ],
}
```

This is a data-shape example, not a standalone Python program. MongoDB stores the timestamp as a datetime; API output uses an ISO string. MongoDB IDs are excluded from inventory query output.

`db.py` provides:

- `get_collection()`
- `save_record(collection, counts=None, *, shelves=None)`
- `get_latest(collection)`
- `get_history(collection, limit=100)`

For example:

```python
collection = get_collection()  # Reuse the collection during application lifetime.
save_record(collection, shelves=shelves)
```

The writer preserves shelf fields supplied by the caller. It also supports legacy count-only records and combined count/shelf snapshots. When counts are omitted, it stores an empty `counts` dictionary. Seed snapshots can omit counts entirely; the web formatter handles both formats.

The latest analyzed upload is stored separately in `latest_photo` under the fixed ID `latest`. A successful subsequent upload replaces that photo. Inventory snapshot persistence remains the responsibility of the planned ML service.

## Web Routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/` | Shelf status, missing items, fill history, alerts, and latest photo |
| GET | `/capture` | Camera capture or image-file upload |
| POST | `/upload` | Forward multipart field `image` to ML `/analyze`; save the latest photo when ML returns success |
| GET | `/latest-photo` | Return the stored image, or 404 when none exists |
| GET | `/health` | Check MongoDB and ML reachability; return 503 when degraded |
| GET | `/api/inventory` | Return chart data, shelf status, and alerts |

`/api/inventory` accepts `limit` (default 100, clamped to 1–500) and `since` (an ISO 8601 timestamp). For example:

```text
/api/inventory?limit=50&since=2026-11-28T00:00:00Z
```

The response includes `shelves`, `fill_history`, and `alerts`, plus legacy count fields `history`, `current`, and `low_stock`. Shelf records are a **list of dictionaries**, not a shelf-name-to-status dictionary. The camera page expects the future ML response to contain a `shelves` list in the same format.

## Tests and Code Quality

Install each subsystem's locked development dependencies before testing. Tests under `tests/` use mocked MongoDB and YOLO where needed; they do not require real services or model downloads during execution. Installing the ML environment still installs its declared ML dependencies.

### Machine Learning Client

From `machine-learning-client`:

```bash
pipenv run black --check .
PYTHONPATH=. pipenv run pylint db.py detector.py layout.py inventory.py seed.py tests
PYTHONPATH=. pipenv run pytest tests \
  --cov=db \
  --cov=detector \
  --cov=layout \
  --cov=inventory \
  --cov=seed \
  --cov-report=term-missing \
  --cov-fail-under=80
```

These are the current ML workflow targets. They do not yet measure `occupancy.py`, `layer_detector.py`, or `layer_assignment.py`; the coverage percentage must not be interpreted as covering the whole ML pipeline.

### Web App

From `web-app`:

```bash
pipenv run black --check .
PYTHONPATH=. pipenv run pylint app.py inventory.py chart_data.py tests
pipenv run pytest tests \
  --cov=app \
  --cov=inventory \
  --cov=chart_data \
  --cov-report=term-missing \
  --cov-fail-under=80
```

Both subsystem CI workflows run on pull requests and pushes to `main`. They currently do not build Docker images.

### Live Smoke Test

The smoke-test script requires a running web app, MongoDB, a working ML service, and a JPEG image. From `web-app`:

```bash
pipenv run python smoke_test.py http://localhost:5050 --image /absolute/path/to/fridge.jpg
```

It currently checks `/health`, `/api/inventory`, and `/upload`. Its upload assertion still requires legacy `counts` in the ML response; it needs updating for shelf-only responses and does not currently check `/latest-photo` or shelf alert correctness. It cannot pass against the seeded-dashboard-only setup without an ML service.

The standalone `try_pipeline.py` script is also pending repair: it still imports `SnackDetector`, while `detector.py` now defines `ShelfDetector`. It writes diagnostic JSON files rather than MongoDB snapshots and does not establish that the deployed three-service flow works.

## Development Workflow

- Use Python 3.12 and separate subsystem environments.
- Work on feature branches and include tests with application changes.
- Run formatting, lint, and relevant tests before opening a PR.
- Request teammate review and wait for passing checks before merging.
- Verify the complete upload → ML → database → dashboard flow before claiming integration is complete.
