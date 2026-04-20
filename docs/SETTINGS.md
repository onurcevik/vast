# VAST Settings Reference

All settings are read from environment variables with the `VAST_` prefix (e.g. `VAST_DATABASE_URL`).
A `.env` file in the project root is also loaded for local development.

Defined in `src/vast/config.py`.

## Development

| Variable | Default | Description |
|----------|---------|-------------|
| `VAST_DEBUG` | `false` | Enable development mode features like API auto-reload. Keep disabled in production. |

## Database and storage

| Variable | Default | Description |
|----------|---------|-------------|
| `VAST_DATABASE_URL` | `sqlite:///./data/vast.db` | SQLAlchemy database URL. |
| `VAST_REDIS_URL` | `redis://localhost:6379/0` | Redis URL used as Celery broker and result backend. |
| `VAST_STORAGE_ROOT` | `./data/blobs` | Local directory for blob storage (uploads, normalized audio). |
| `VAST_DELETE_BLOBS_AFTER_SUCCESS` | `true` | Delete the original upload blob after a job succeeds. |

## Uploads and media

| Variable | Default | Description |
|----------|---------|-------------|
| `VAST_MAX_UPLOAD_BYTES` | `524288000` (500 MB) | Maximum allowed file size for uploads and URL downloads. |
| `VAST_FFMPEG_TIMEOUT_SECONDS` | `600` | Timeout in seconds for ffmpeg/ffprobe su?bprocesses. |

## Whisper

| Variable | Default | Description |
|----------|---------|-------------|
| `VAST_WHISPER_MODEL` | `tiny` | OpenAI Whisper model name (`tiny`, `base`, `small`, `medium`, `large`). |

## Worker

| Variable | Default | Description |
|----------|---------|-------------|
| `VAST_WORKER_CONCURRENCY` | `1` | Number of concurrent Celery worker processes. Default of 1 is safest for CPU-bound Whisper workloads. Increase if you have GPU or extra RAM. |
| `VAST_CELERY_TASK_TIME_LIMIT` | `3600` | Hard time limit in seconds for the `process_job` task. Worker kills the task process after this. |
| `VAST_CELERY_TASK_SOFT_TIME_LIMIT` | `3300` | Soft time limit in seconds. Raises `SoftTimeLimitExceeded` inside the task so it can fail gracefully with a clear error. Must be less than `VAST_CELERY_TASK_TIME_LIMIT`. |
