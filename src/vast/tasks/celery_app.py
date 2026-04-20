import logging

from celery import Celery
from celery.signals import after_setup_logger

from vast.config import get_settings


class ExtraFormatter(logging.Formatter):
    _base_keys = frozenset(logging.makeLogRecord({}).__dict__.keys())

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        # Keep standard log format, then append dynamic `extra` fields as key=value.
        extras = [
            (key, value)
            for key, value in record.__dict__.items()
            if key not in self._base_keys and key not in {"message", "asctime"}
        ]
        if not extras:
            return base
        pairs = " ".join(f"{key}={value}" for key, value in sorted(extras))
        return f"{base} | {pairs}"


@after_setup_logger.connect
def _install_extra_formatter(logger: logging.Logger, *args, **kwargs) -> None:
    formatter = ExtraFormatter("%(levelname)s [%(name)s] %(message)s")
    for handler in logger.handlers:
        handler.setFormatter(formatter)


def make_celery() -> Celery:
    settings = get_settings()
    app = Celery(
        "vast",
        broker=settings.redis_url,
        backend=settings.redis_url,
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        worker_hijack_root_logger=False,
        task_track_started=True,
        task_annotations={
            "vast.process_job": {
                "time_limit": settings.celery_task_time_limit,
                "soft_time_limit": settings.celery_task_soft_time_limit,
            },
        },
    )
    return app


celery = make_celery()

# Explicit import to register task decorated in transcribe.py.
from vast.tasks import transcribe as _transcribe_tasks  # noqa: E402, F401


def run_worker() -> None:
    """Entrypoint for `vast-worker` script."""
    settings = get_settings()
    celery.worker_main([
        "worker",
        "--loglevel=info",
        f"--concurrency={settings.worker_concurrency}",
    ])
