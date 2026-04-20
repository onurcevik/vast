import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from vast.db.models import Job, JobStatus


class _UnsetType:
    """Sentinel: _UNSET means 'leave unchanged'; None means 'set to NULL'."""

    __slots__ = ()


_UNSET = _UnsetType()


def create_job(
    db: Session,
    *,
    source_type: str,
    source_ref: str,
    storage_key: str | None = None,
) -> Job:
    job = Job(source_type=source_type, source_ref=source_ref, storage_key=storage_key)
    db.add(job)
    db.commit()
    return job


def get_job(db: Session, job_id: uuid.UUID) -> Job | None:
    return db.get(Job, job_id)


def delete_job(db: Session, job_id: uuid.UUID) -> bool:
    """Remove job row. Returns False if not found."""
    job = db.get(Job, job_id)
    if job is None:
        return False
    db.delete(job)
    db.commit()
    return True


def list_jobs(db: Session, *, limit: int = 50, offset: int = 0) -> list[Job]:
    stmt = (
        select(Job).order_by(Job.created_at.desc()).limit(limit).offset(offset)
    )
    return list(db.scalars(stmt).all())


def set_celery_task_id(db: Session, job_id: uuid.UUID, celery_task_id: str) -> Job | None:
    job = db.get(Job, job_id)
    if job is None:
        return None
    job.celery_task_id = celery_task_id
    db.commit()
    return job


def try_begin_running(
    db: Session, job_id: uuid.UUID, *, progress: int, stage: str
) -> bool:
    """Set status to running only if currently queued (avoids overwriting cancelled)."""
    stmt = (
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.QUEUED)
        .values(
            status=JobStatus.RUNNING,
            progress=progress,
            stage=stage,
            started_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
    )
    res = db.execute(stmt)
    db.commit()
    return res.rowcount > 0


def is_stale_running(job: Job, stale_seconds: int) -> bool:
    """Return True when a RUNNING job appears abandoned by its worker."""
    if job.status != JobStatus.RUNNING:
        return False
    cutoff = datetime.now(UTC) - timedelta(seconds=stale_seconds)
    updated_at = (
        job.updated_at
        if job.updated_at.tzinfo is not None
        else job.updated_at.replace(tzinfo=UTC)
    )
    return updated_at < cutoff


def mark_job_cancelled(
    db: Session, job_id: uuid.UUID, *, error: str = "cancelled"
) -> Job | None:
    """Set cancelled for queued or running jobs; idempotent for terminal states."""
    job = db.get(Job, job_id)
    if job is None:
        return None
    if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED, JobStatus.CANCELLED):
        return job
    now = datetime.now(UTC)
    job.status = JobStatus.CANCELLED
    job.error = error
    job.progress = None
    job.stage = None
    job.updated_at = now
    if job.finished_at is None:
        job.finished_at = now
    db.commit()
    return job



def update_job_status(
    db: Session,
    job_id: uuid.UUID,
    status: JobStatus,
    *,
    transcript: str | None | _UnsetType = _UNSET,
    error: str | None | _UnsetType = _UNSET,
    storage_key: str | None | _UnsetType = _UNSET,
    progress: int | None | _UnsetType = _UNSET,
    stage: str | None | _UnsetType = _UNSET,
) -> Job | None:
    job = db.get(Job, job_id)
    if job is None:
        return None
    # Never overwrite a terminal status set by another process (e.g. cancel).
    terminal = (JobStatus.CANCELLED, JobStatus.SUCCEEDED, JobStatus.FAILED)
    if job.status in terminal and status != job.status:
        return job
    now = datetime.now(UTC)
    job.status = status
    if transcript is not _UNSET:
        job.transcript = transcript
    if error is not _UNSET:
        job.error = error
    if storage_key is not _UNSET:
        job.storage_key = storage_key
    if progress is not _UNSET:
        job.progress = progress
    if stage is not _UNSET:
        job.stage = stage
    if status in (
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
    ):
        if job.finished_at is None:
            job.finished_at = now
    job.updated_at = now
    db.commit()
    return job
