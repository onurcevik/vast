# VAST — Video & Audio Search Toolkit

Transcribe **video and audio** files from uploads or HTTP/HTTPS URLs using [OpenAI Whisper](https://github.com/openai/whisper) on-device. Whisper runs on the **audio track** after ffmpeg normalization. Jobs execute asynchronously via Celery; clients poll for status and read transcripts.

## Architecture

```
Browser ──► FastAPI (api) ──► SQLite ◄── Celery worker
                │                              │
            StaticFiles                   Whisper + ffmpeg
                │                              │
          HTML/CSS/JS                   BlobStorage (local FS)
```

- **API** — FastAPI serving REST endpoints and a vanilla JS frontend.
- **Worker** — Celery task: fetch/normalize audio with ffmpeg, transcribe with Whisper, persist results.
- **Broker** — Redis for Celery message passing and result backend.
- **Storage** — Local filesystem blob storage behind a `BlobStorage` protocol.
- **Database** — SQLite (default) or PostgreSQL via SQLAlchemy + Alembic.

## Project layout

```
src/vast/                # installable package (pip install -e .)
  api/                   # FastAPI app, routes, Pydantic schemas
  db/                    # SQLAlchemy models, session factory, repository
  services/              # orchestration, media processing, security, transcriber
  storage/               # BlobStorage protocol + local filesystem backend
  tasks/                 # Celery app + process_job task
  static/                # vanilla JS frontend (served at /)
  config.py              # pydantic-settings (VAST_* env vars)
  constants.py           # shared constants (source types, allowed extensions)
alembic/                 # database migrations
tests/                   # pytest suite (58 tests, no external deps)
```

## Quick start

### Docker (recommended)

```bash
docker compose up --build
```

Open <http://localhost:8000> in your browser.

Services: `api` (port 8000), `worker`, `redis` (port 6379).
The API container runs `alembic upgrade head` on startup — the worker waits for the API to be healthy before starting.
SQLite DB and blobs live on a shared `vast-data` volume. Whisper model weights persist in a `whisper-cache` volume.

### Local development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

cp .env.example .env      # review and edit
alembic upgrade head       # create/migrate DB

# API (auto-reload)
uvicorn vast.api.app:app --reload --port 8000

# Worker (separate terminal, needs Redis running)
celery -A vast.tasks.celery_app:celery worker --loglevel=info
```

For real transcription, install ML deps: `pip install -e ".[dev,ml]"` (pulls `openai-whisper` + PyTorch). Model weights download on first job to `~/.cache/whisper/`.

Or use the Makefile shortcuts:

```bash
make install   # create .venv + pip install -e ".[dev]"
make migrate   # alembic upgrade head
make api       # uvicorn with reload
make worker    # celery worker
make test      # pytest -v
make lint      # ruff check
make check     # lint + test
```

### GPU (optional)

The default Docker worker uses **CPU-only** PyTorch. With [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) installed:

```bash
WHISPER_TORCH=cuda docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --build
```

## Running tests

```bash
pytest -v
```

58 tests, all pass in ~2s. Tests use in-memory SQLite with `StaticPool` — no Redis, no ffmpeg, no Whisper, no external deps. Celery tasks run eagerly via `task_always_eager=True`.

## API reference

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Liveness probe (always 200) |
| GET | `/ready` | Readiness probe (checks DB, Redis, storage; 503 if unhealthy) |
| POST | `/jobs` | Create a URL job |
| POST | `/jobs/upload` | Upload a file and create a job |
| GET | `/jobs` | List jobs (`?limit=50&offset=0`) |
| GET | `/jobs/{id}` | Get a single job |
| POST | `/jobs/{id}/cancel` | Cancel a queued/running job |
| DELETE | `/jobs/{id}` | Delete a job and its blobs |
| GET | `/` | Web UI |

### Create a URL job

```bash
curl -X POST http://localhost:8000/jobs \
  -H 'Content-Type: application/json' \
  -d '{"source_type": "url", "source_ref": "https://example.com/audio.mp3"}'
```

### Upload a file

```bash
curl -X POST http://localhost:8000/jobs/upload \
  -F "file=@/path/to/audio.wav"
```

Poll `GET /jobs/{id}` until `status` is `succeeded` or `failed`.

## Configuration

All settings use the `VAST_` prefix and are read from environment variables or `.env`. See `.env.example`.

| Variable | Default | Notes |
|----------|---------|-------|
| `VAST_DATABASE_URL` | `sqlite:///./data/vast.db` | Postgres URL works too |
| `VAST_REDIS_URL` | `redis://localhost:6379/0` | Celery broker + result backend |
| `VAST_STORAGE_ROOT` | `./data/blobs` | Local blob storage directory |
| `VAST_DELETE_BLOBS_AFTER_SUCCESS` | `true` | Remove source blobs after transcription |
| `VAST_MAX_UPLOAD_BYTES` | `524288000` (500 MB) | Upload and download size limit |
| `VAST_WHISPER_MODEL` | `tiny` | `tiny`, `base`, `small`, `medium`, `large` |
| `VAST_FFMPEG_TIMEOUT_SECONDS` | `600` | Max seconds for ffmpeg normalization |
| `VAST_CELERY_TASK_TIME_LIMIT` | `3600` | Hard time limit for `process_job` (seconds) |
| `VAST_CELERY_TASK_SOFT_TIME_LIMIT` | `3300` | Soft limit — raises `SoftTimeLimitExceeded` for graceful failure |
| `VAST_WORKER_CONCURRENCY` | `1` | Celery worker processes (keep at 1 for SQLite) |
| `VAST_STALE_JOB_THRESHOLD_SECONDS` | `300` | Seconds since last update before a RUNNING job is considered abandoned by its worker |

## Migrations

```bash
alembic revision --autogenerate -m "describe_change"
alembic upgrade head
alembic downgrade -1
```

## Upcoming

Not implemented here yet; kept for orientation only.

- **Blob storage backends** — S3-compatible (or similar) implementation behind the existing `BlobStorage` interface; keep local FS for dev, cloud/object storage for production.
- **RAG / search over transcripts** — Embeddings and vector storage to query and retrieve across transcribed content (additive module; no premature stubs in core phases).

See `docs/PHASE_GUIDE.md` for phased scope and acceptance notes.

## License

[MIT](LICENSE) — see the `LICENSE` file in the repository root.
