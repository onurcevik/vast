"""Orchestration layer for job lifecycle. Routes call this, not the repo directly."""

import logging
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from vast.constants import SOURCE_TYPES
from vast.db import repository as repo
from vast.db.models import Job, JobStatus

logger = logging.getLogger(__name__)


def _revoke_celery_task_id(celery_task_id: str | None, job_id: uuid.UUID) -> None:
    """Best-effort revoke so a queued or in-flight task stops updating this job."""
    if not celery_task_id:
        return
    from vast.tasks.celery_app import celery

    try:
        celery.control.revoke(celery_task_id, terminate=False)
    except Exception:
        logger.exception("celery revoke failed for job %s", job_id)


def _enqueue(db: Session, job: Job) -> None:
    """Dispatch the Celery task and persist its ID on the job row."""
    from vast.tasks.transcribe import process_job

    try:
        async_result = process_job.delay(str(job.id))
    except Exception:
        # Persist failure so jobs never remain queued forever when broker is unavailable.
        repo.update_job_status(
            db, job.id, JobStatus.FAILED, error="failed to enqueue task"
        )
        raise
    repo.set_celery_task_id(db, job.id, async_result.id)


def create_job(db: Session, *, source_type: str, source_ref: str) -> Job:
    """Create a URL-sourced job and enqueue it for processing."""
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"invalid source_type: {source_type}")
    job = repo.create_job(db, source_type=source_type, source_ref=source_ref)
    _enqueue(db, job)
    return job


def create_upload_job(
    db: Session, *, source_ref: str, storage_key: str, file_path: Path
) -> Job:
    """Persist an uploaded file to blob storage, create a job row, and enqueue it.

    Rolls back the blob write if DB creation or enqueue fails so no orphan
    blobs are left on disk.
    """
    from vast.storage import get_storage

    storage = get_storage()
    storage.put_from_path(storage_key, file_path)
    job = None
    try:
        job = repo.create_job(
            db,
            source_type="upload",
            source_ref=source_ref,
            storage_key=storage_key,
        )
        _enqueue(db, job)
        return job
    except Exception:
        # Blob was written before DB/enqueue; roll back storage on any later failure.
        try:
            storage.delete(storage_key)
        except Exception:
            logger.exception("orphan blob cleanup failed for key %s", storage_key)
        # Clear the dangling reference so the FAILED row doesn't point at a deleted blob.
        if job is not None:
            try:
                job.storage_key = None
                db.commit()
            except Exception:
                logger.exception("failed to clear storage_key for job %s", job.id)
        raise


def get_job(db: Session, job_id: uuid.UUID) -> Job | None:
    """Return a single job by ID, or None if not found."""
    return repo.get_job(db, job_id)


def list_jobs(db: Session, *, limit: int = 50, offset: int = 0) -> list[Job]:
    """Return jobs ordered by creation time descending."""
    return repo.list_jobs(db, limit=limit, offset=offset)


def delete_job(db: Session, job_id: uuid.UUID) -> bool:
    """Revoke task if needed, remove DB row first, then best-effort blob delete."""
    from vast.storage import get_storage

    job = repo.get_job(db, job_id)
    if job is None:
        return False
    storage_key = job.storage_key
    if job.status in (JobStatus.QUEUED, JobStatus.RUNNING):
        _revoke_celery_task_id(job.celery_task_id, job_id)
    if not repo.delete_job(db, job_id):
        return False
    if storage_key:
        try:
            get_storage().delete(storage_key)
        except Exception:
            logger.exception("storage delete failed for job %s", job_id)
    return True


def cancel_job(db: Session, job_id: uuid.UUID) -> Job | None:
    """Mark job cancelled and best-effort revoke the queued Celery task.

    Returns the updated job, or None if not found. Idempotent for already-terminal jobs.
    """
    job_before = repo.get_job(db, job_id)
    if job_before is None:
        return None
    prev_status = job_before.status
    job = repo.mark_job_cancelled(db, job_id, error="cancelled")
    if job is None:
        return None
    if prev_status in (JobStatus.QUEUED, JobStatus.RUNNING):
        _revoke_celery_task_id(job.celery_task_id, job_id)
    return job
