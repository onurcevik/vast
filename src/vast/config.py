from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    debug: bool = False
    database_url: str = "sqlite:///./data/vast.db"
    redis_url: str = "redis://localhost:6379/0"
    storage_root: str = "./data/blobs"
    delete_blobs_after_success: bool = True
    max_upload_bytes: int = 500 * 1024 * 1024  # 500 MB
    whisper_model: str = "tiny" # "tiny", "base", "small", "medium", "large"
    ffmpeg_timeout_seconds: int = 600 # 10 min: ffmpeg process killed → failure
    celery_task_time_limit: int = 3600 # 1 hour: task killed → failure
    celery_task_soft_time_limit: int = 3300 # 55 min: task not killed → graceful failure
    worker_concurrency: int = 1 # 1 worker per CPU core
    stale_job_threshold_seconds: int = 300  # 5 min: job not updated → worker likely dead

    # Read VAST_* variables from env and .env in local development.
    model_config = SettingsConfigDict(env_prefix="VAST_", env_file=".env")

    @property
    def storage_path(self) -> Path:
        return Path(self.storage_root)


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def override_settings(s: Settings) -> None:
    """Test helper: swap in a custom Settings instance."""
    global _settings
    _settings = s
