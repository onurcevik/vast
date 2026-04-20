# syntax=docker/dockerfile:1
# Worker image: ML wheels are installed in `worker-ml` *before* app COPY, so editing
# source only rebuilds the thin `pip install .` layer. Enable BuildKit for pip cache mounts.

FROM python:3.12-slim AS runtime

WORKDIR /app

# --- Heavy deps: no application COPY here — cache survives code changes ---
# Default: CPU-only PyTorch. Default `pip install torch` on Linux pulls CUDA wheels.
# GPU: docker compose build --build-arg WHISPER_TORCH=cuda (see docker-compose.gpu.yml).
FROM runtime AS worker-ml
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && \
    rm -rf /var/lib/apt/lists/*
ARG WHISPER_TORCH=cpu
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install 'setuptools==68.2.2' wheel && \
    if [ "$WHISPER_TORCH" = "cuda" ]; then \
      pip install 'torch==2.6.0' && pip install 'openai-whisper==20240930' --no-build-isolation; \
    else \
      pip install 'torch==2.6.0+cpu' --index-url https://download.pytorch.org/whl/cpu && \
      pip install 'openai-whisper==20240930' --no-build-isolation; \
    fi

# --- Application (api): no PyTorch ---
FROM runtime AS app

COPY pyproject.toml README.md ./
COPY src/ src/
COPY alembic/ alembic/
COPY alembic.ini ./

RUN pip install --no-cache-dir .

ENV VAST_DATABASE_URL="sqlite:////app/data/vast.db" \
    VAST_REDIS_URL="redis://redis:6379/0" \
    VAST_STORAGE_ROOT="/app/data/blobs"

FROM app AS api
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn vast.api.app:app --host 0.0.0.0 --port 8000"]

# --- Worker: ML base + same app tree as api ---
FROM worker-ml AS worker

COPY pyproject.toml README.md ./
COPY src/ src/
COPY alembic/ alembic/
COPY alembic.ini ./

RUN pip install --no-cache-dir .

ENV VAST_DATABASE_URL="sqlite:////app/data/vast.db" \
    VAST_REDIS_URL="redis://redis:6379/0" \
    VAST_STORAGE_ROOT="/app/data/blobs"

CMD ["sh", "-c", "celery -A vast.tasks.celery_app:celery worker --loglevel=info --concurrency=${VAST_WORKER_CONCURRENCY:-1}"]
