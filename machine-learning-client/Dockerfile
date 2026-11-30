FROM python:3.12-slim

WORKDIR /app

# Configure Python and Ultralytics runtime behavior.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/app/.ultralytics

# Install system libraries required by OpenCV and PyTorch.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Copy dependency configuration.
COPY Pipfile Pipfile.lock ./

# Install Pipenv and CPU-only PyTorch.
RUN pip install --no-cache-dir pipenv

RUN pip install --no-cache-dir \
    torch==2.2.2 \
    torchvision==0.17.2 \
    --index-url https://download.pytorch.org/whl/cpu

# Install the remaining locked Python dependencies.
RUN pipenv requirements > /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt \
    && pip check \
    && rm /tmp/requirements.txt

# Download the pretrained object detection model at build time.
RUN python -c "from ultralytics import YOLO; YOLO('yolo11m.pt')"

# Copy application modules.
COPY app.py \
    pipeline.py \
    detector.py \
    layer_detector.py \
    layer_assignment.py \
    occupancy.py \
    db.py \
    ./

# Copy the custom-trained refrigerator layer model.
COPY weights/fridge_layers.pt ./weights/fridge_layers.pt

# Verify that both models can be loaded.
RUN python -c "from pipeline import FridgePipeline; FridgePipeline()"

EXPOSE 5001

CMD ["python", "app.py"]