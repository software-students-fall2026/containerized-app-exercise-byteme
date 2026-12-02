# Fridge Shelf Tracker

[![ML Client CI](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/ml-client-ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/ml-client-ci.yml)
[![Web App CI](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/web-app-ci.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/web-app-ci.yml)
[![Lint](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/lint.yml/badge.svg)](https://github.com/software-students-fall2026/containerized-app-exercise-byteme/actions/workflows/lint.yml)

Fridge Shelf Tracker tells you how well stocked each shelf of your fridge is. Take or upload a photo of the fridge and the system detects each shelf, finds the objects on it, and reports a stock status per shelf. The web dashboard shows the latest status of every shelf, a history chart over time, and alerts for shelves that are empty or running low. Each person signs in with their own account before using the dashboard.

The system is made of three containers: a **machine learning client** (YOLO models behind a Flask API), a **web app** (Flask dashboard), and a **MongoDB** database.

## Team

- [Tracy](https://github.com/TracyWang0904): web backend and web Dockerfile
- [Emma](https://github.com/emma6594): camera interface, dashboard, login, charts, and Docker Compose
- [Uuree](https://github.com/Uuriii1003): database helpers, CI, seed data, and documentation
- [Jingjing](https://github.com/JingjingWang129): object and layer detection, ML pipeline, and ML container

## Architecture

```text
Browser camera / image upload
              |
              v
      web-app  POST /upload
              |
              v
   ml-client  POST /analyze
              |
              v
Object detection + layer detection -> shelf analysis -> MongoDB
                                                           |
                                                           v
                                              web-app  GET /api/inventory
                                                           |
                                                           v
                                                       Dashboard
```

| Container | Purpose | Port |
| --- | --- | --- |
| `web-app` | Flask, pymongo, Chart.js; accepts images and shows results | `5050` on your computer (`5000` in the container) |
| `ml-client` | Flask service running the YOLO models and saving each result to MongoDB | `5001` (internal only) |
| `mongodb` | Official `mongo` image; stores inventory snapshots and the latest photo | `27017` (internal only) |

## How the Analysis Works

1. A YOLO object detector finds items in the photo.
2. A separately trained YOLO model (fine-tuned on our own labeled fridge photos) finds the shelf layers.
3. Each object is assigned to the shelf layer it overlaps most (at least 50%).
4. For each shelf, the union area of its objects divided by the shelf area gives an occupancy ratio.
5. The ratio is mapped to a status and saved to MongoDB as one snapshot.

This measures two-dimensional image coverage, not physical fridge volume.

| Status | Occupancy ratio |
| --- | --- |
| `empty` | Exactly 0 |
| `low_stock` | Greater than 0 and below 0.20 |
| `medium_stock` | 0.20 to below 0.80 |
| `high_stock` | 0.80 to below 1 |
| `full` | Exactly 1 |

The dashboard raises an alert for every shelf that is `empty` or `low_stock`. Shelves are named `S1`, `S2`, ... from top to bottom. The `missing` list in each shelf record is currently always empty because comparing against an expected-item list is not implemented.

## Requirements

- Docker with Docker Compose
- Python 3.12 and Pipenv (only to run tests or the smoke test locally)
- A browser; camera capture works on `localhost` or HTTPS

## Run the System

From the repository root:

```bash
docker compose up --build
```

The first build downloads PyTorch and YOLO weights and can take several minutes. When `docker compose ps` shows all three services as `healthy`, open:

[http://localhost:5050](http://localhost:5050)

You'll land on the login page. Click **Register**, pick a username and a password (at least 8 characters), and you'll go straight to the dashboard. Then, use the camera page (`/capture`) to take or upload a fridge photo, and return to the dashboard to see the shelf statuses, alerts, and history. Use **Log Out** in the top right corner to sign out.

Check that everything is reachable:

```bash
curl http://localhost:5050/health
```

It should return `"status": "ok"` with `mongodb` and `ml_client` both `ok`.

Stop the system with `Ctrl+C`, then:

```bash
docker compose down
```

To also delete the stored data, use `docker compose down -v`.

### Environment variables

Docker Compose sets all variables the containers need, so no `.env` file is required to run the system. The optional settings are the port on your computer and the session secret:

| Variable | Purpose | Default |
| --- | --- | --- |
| `WEB_HOST_PORT` | Port the dashboard is published on | `5050` |
| `MONGO_URI` | MongoDB address used by both subsystems | `mongodb://mongodb:27017` |
| `MONGO_DB_NAME` | Database name used by the web app | `fridge_tracker` |
| `ML_CLIENT_URL` | Address the web app uses to reach the ML service | `http://ml-client:5001` |
| `SECRET_KEY` | Signs login sessions. Set a long random value in `.env` for anything beyond local testing | `dev-only-change-me` |

To use a different port, for example if 5050 is taken:

```bash
WEB_HOST_PORT=8080 docker compose up --build
```

To set your own `SECRET_KEY`, create `.env` in the repository root from the example and edit it:

```bash
cp .env.example .env
```

Then replace `change-me-to-a-long-random-string` with a random value, for example the output of:

```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

(Use `python` instead of `python3` on Windows.) Docker Compose reads `SECRET_KEY` from this file automatically.

`.env.example` contains the same variables with localhost addresses for running the Python apps outside Docker. Copy it to `.env` and load it into your terminal with `set -a; source .env; set +a`. The Python apps do not load `.env` on their own. Docker Compose reads it only to fill in values like `SECRET_KEY`. Do not commit `.env` or put real credentials in `.env.example`.

The ML client always uses the database `fridge_tracker` and collection `inventory`, so keep `MONGO_DB_NAME=fridge_tracker`.

### Starter data

The system works with an empty database: every uploaded photo creates a new snapshot. No import is required.

To fill the dashboard with demo history without uploading photos, start a local MongoDB and run the seed script (it is not part of the Compose stack):

```bash
docker run --name shelf-mongodb -p 127.0.0.1:27017:27017 -v shelf-mongo-data:/data/db -d mongo
cd machine-learning-client
pipenv --python 3.12
pipenv sync --dev
MONGO_URI="mongodb://localhost:27017" pipenv run python seed.py
```

Then run the web app against it:

```bash
cd ../web-app
pipenv --python 3.12
pipenv sync --dev
MONGO_URI="mongodb://localhost:27017" MONGO_DB_NAME="fridge_tracker" ML_CLIENT_URL="http://localhost:5001" pipenv run flask --app app:create_app run --port 5050
```

The script adds three snapshots (November 28, 2026 at 09:00, 10:00 and 11:00 UTC) using the same status rules as the real pipeline. It is repeatable: running it again adds no duplicates and never deletes real data. Without an ML service, the dashboard works and `/health` reports `degraded`, but uploading a photo returns an ML connection error. Stop the database with `docker stop shelf-mongodb`.

### Windows (PowerShell)

`docker compose up --build`, `docker compose down` and the other Docker commands work the same way. These commands differ:

Check health (use `curl.exe`, because `curl` is an alias in PowerShell):

```powershell
curl.exe http://localhost:5050/health
```

Use a different port:

```powershell
$env:WEB_HOST_PORT=8080; docker compose up --build
```

Create a `.env` with a random `SECRET_KEY`:

```powershell
"SECRET_KEY=$(python -c 'import secrets; print(secrets.token_hex(32))')" | Out-File -Encoding ascii .env
```

Seed the database and run the web app locally (set the variables first, then run the command):

```powershell
$env:MONGO_URI="mongodb://localhost:27017"
pipenv run python seed.py
```

```powershell
$env:MONGO_URI="mongodb://localhost:27017"
$env:MONGO_DB_NAME="fridge_tracker"
$env:ML_CLIENT_URL="http://localhost:5001"
pipenv run flask --app app:create_app run --port 5050
```

Run tests and lint (set `PYTHONPATH` first):

```powershell
$env:PYTHONPATH="."
pipenv run pylint app.py inventory.py chart_data.py tests
```

## Inventory Data Contract

Each snapshot in `fridge_tracker.inventory` has a UTC timestamp and a list of shelves:

```python
{
    "timestamp": datetime.now(timezone.utc),
    "shelves": [
        {
            "shelf_id": "S1",
            "fill_ratio": 0.42,
            "status": "medium_stock",
            "detected": ["apple", "bottle"],
            "missing": [],
            "alert": False,
        }
    ],
}
```

This is a data-shape example, not a runnable program. The API returns the timestamp as an ISO 8601 string. Older records with only a `counts` dictionary are still supported. The latest uploaded photo is stored separately in the `latest_photo` collection and replaced by each successful upload. Accounts are stored in the `users` collection as a username and a hashed password; plain-text passwords are never saved.

## Web Routes

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/` | Dashboard: shelf status, alerts, history, latest photo |
| GET | `/capture` | Camera capture or image-file upload |
| POST | `/upload` | Validate the image (JPEG, PNG or WebP, max 10 MB) and forward it to ML `/analyze` |
| GET | `/latest-photo` | Return the stored image, or 404 when none exists |
| GET | `/health` | Check MongoDB and the ML service; 503 when either is unreachable |
| GET | `/api/inventory` | Chart data, shelf statuses, and alerts |
| GET, POST | `/register` | Create an account (password at least 8 characters) and log in |
| GET, POST | `/login` | Log in; `?next=` returns you to the page you were trying to open |
| POST | `/logout` | Log out and return to the login page |

Every route except `/login`, `/register`, and `/health` requires login. Logged-out page visits redirect to `/login`; logged-out API calls and uploads return `401`.

`/api/inventory` accepts `limit` (default 100, clamped to 1-500) and `since` (an ISO 8601 timestamp), for example `/api/inventory?limit=50&since=2026-11-28T00:00:00Z`. The response contains `shelves`, `fill_history`, and `alerts`, plus the legacy fields `history`, `current`, and `low_stock`.

The ML service exposes `POST /analyze` (multipart field `image`) and `GET /health`.

## Tests and Code Quality

Install each subsystem's dependencies first with `pipenv sync --dev`. Tests mock MongoDB and the YOLO models, so they need no running services or model downloads. Run these from each subsystem directory; they are the same commands the CI workflows run.

### Machine learning client

From `machine-learning-client`:

```bash
pipenv run black --check .
PYTHONPATH=. pipenv run pylint app.py pipeline.py occupancy.py db.py detector.py layout.py inventory.py seed.py tests
PYTHONPATH=. pipenv run pytest tests \
  --cov=app --cov=pipeline --cov=occupancy --cov=db --cov=detector \
  --cov=layout --cov=inventory --cov=seed \
  --cov-report=term-missing --cov-fail-under=80
```

### Web app

From `web-app`:

```bash
pipenv run black --check .
PYTHONPATH=. pipenv run pylint app.py inventory.py chart_data.py tests
pipenv run pytest tests \
  --cov=app --cov=inventory --cov=chart_data \
  --cov-report=term-missing --cov-fail-under=80
```

Both CI workflows run on pull requests and pushes to `main`, and each also builds its Docker image.

### Smoke test of the running system

With the system running, from `web-app`:

```bash
pipenv run python smoke_test.py http://localhost:5050 --image /absolute/path/to/fridge.jpg
```

It registers a temporary `smoke_...` account, then checks `/health`, `/api/inventory`, and `/upload`. The upload must return at least one shelf, and every shelf must have a `shelf_id` and a `status`. Pass your own photo with `--image` (the default, `sample.jpg`, is not included in the repository). The URL is optional and defaults to `http://localhost:5050`.

## Development Workflow

- All changes are made on feature branches and merged through pull requests.
- Another teammate reviews each pull request and the CI checks must pass before merging.
- Run formatting, linting, and tests before opening a pull request.