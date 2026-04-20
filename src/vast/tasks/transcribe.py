"""Celery task: fetch/normalize audio, run Whisper, persist transcript."""

import logging
import shutil
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from celery.exceptions import SoftTimeLimitExceeded

from vast.config import get_settings
from vast.tasks.celery_app import celery

logger = logging.getLogger(__name__)


def _cancelled_result(job_id: str) -> dict:
    return {"job_id": job_id, "status": "cancelled", "detail": "cancelled"}


def _elapsed_ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


@celery.task(name="vast.process_job")
def process_job(job_id: str) -> dict:
    # Imported here rather than at module level to break the circular import
    # between the Celery task module and the app modules (db, services, storage)
    # that all transitively import celery_app to access the Celery instance.
    from vast.db import repository as repo
    from vast.db.models import JobStatus
    from vast.db.session import get_session_factory
    from vast.services.errors import public_job_error_message
    from vast.services.media import download_from_url, normalize_audio
    from vast.services.transcriber import transcribe as run_whisper
    from vast.storage import get_storage

    # Monotonic clock is stable for duration measurement (immune to wall-clock changes).
    t0 = time.monotonic()

    try:
        uid = uuid.UUID(job_id)
    except ValueError:
        logger.error("invalid job id: %s", job_id)
        return {"job_id": job_id, "status": "error", "detail": "invalid job id"}

    session = None
    try:
        session = get_session_factory()()
        settings = get_settings()
        job = repo.get_job(session, uid)
        if job is None:
            logger.warning("job not found: %s", job_id)
            return {"job_id": job_id, "status": "error", "detail": "job not found"}

        if job.status == JobStatus.CANCELLED:
            return _cancelled_result(job_id)

        if job.status in (JobStatus.SUCCEEDED, JobStatus.FAILED):
            return {"job_id": job_id, "status": "skipped", "detail": "already terminal"}

        # Claim the job atomically, or recover if another worker touched it first.
        if job.status == JobStatus.QUEUED:
            if not repo.try_begin_running(session, uid, progress=0, stage="fetching"):
                job = repo.get_job(session, uid)
                if job is None:
                    return {"job_id": job_id, "status": "error", "detail": "job not found"}
                if job.status == JobStatus.CANCELLED:
                    return _cancelled_result(job_id)
                if job.status != JobStatus.RUNNING:
                    logger.warning(
                        "unexpected job state %s for %s after try_begin_running",
                        job.status,
                        job_id,
                    )
                    return {"job_id": job_id, "status": "error", "detail": "unexpected job state"}
        elif job.status == JobStatus.RUNNING:
            # Only reclaim stale RUNNING jobs; otherwise leave active workers alone.
            if not repo.is_stale_running(job, settings.stale_job_threshold_seconds):
                return {"job_id": job_id, "status": "skipped", "detail": "already running"}
            logger.warning(
                "reclaiming stale running job %s",
                job_id,
                extra={"job_id": job_id, "stage": "reclaiming"},
            )
            repo.update_job_status(
                session, uid, JobStatus.RUNNING, progress=0, stage="fetching"
            )
        else:
            logger.warning("unexpected initial job state %s for %s", job.status, job_id)
            return {"job_id": job_id, "status": "error", "detail": "unexpected job state"}

        job = repo.get_job(session, uid)
        if job is None:
            return {"job_id": job_id, "status": "error", "detail": "job not found"}
        if job.status == JobStatus.CANCELLED:
            return _cancelled_result(job_id)

        logger.info(
            "job %s started, source_type=%s", job_id, job.source_type,
            extra={"job_id": job_id, "source_type": job.source_type, "stage": "fetching"},
        )

        def is_cancelled() -> bool:
            # Refresh session state so worker sees cancellation updates from API process.
            session.expire_all()
            j = repo.get_job(session, uid)
            return j is not None and j.status == JobStatus.CANCELLED

        storage = get_storage()
        audio_key: str | None = None

        # Stage pipeline runs in temp workspace: fetch source -> normalize -> transcribe.
        with tempfile.TemporaryDirectory() as td:
            temp_dir = Path(td)
            if job.source_type == "upload":
                if not job.storage_key:
                    raise ValueError("missing upload source blob")
                source_key = job.storage_key
                source_path = temp_dir / "source"
                # Copy file-to-file to avoid loading large uploads into RAM.
                shutil.copyfile(storage.get_path(source_key), source_path)
            elif job.source_type == "url":
                parsed = urlparse(job.source_ref)
                file_name = Path(parsed.path).name or "download.bin"
                source_path = temp_dir / file_name
                source_key = None
                download_from_url(job.source_ref, source_path, settings.max_upload_bytes)
            else:
                raise ValueError(f"unsupported source_type: {job.source_type}")

            if is_cancelled():
                return _cancelled_result(job_id)

            logger.info(
                "job %s stage=normalizing", job_id,
                extra={"job_id": job_id, "stage": "normalizing"},
            )
            repo.update_job_status(
                session, uid, JobStatus.RUNNING, progress=30, stage="normalizing"
            )
            normalized_path = temp_dir / "audio.wav"
            normalize_audio(source_path, normalized_path)

            if is_cancelled():
                return _cancelled_result(job_id)

            logger.info(
                "job %s stage=transcribing", job_id,
                extra={"job_id": job_id, "stage": "transcribing"},
            )
            repo.update_job_status(
                session, uid, JobStatus.RUNNING, progress=60, stage="transcribing"
            )
            transcript = run_whisper(normalized_path, settings.whisper_model)

            if is_cancelled():
                return _cancelled_result(job_id)

            audio_key = f"{uid}/audio.wav"
            # Persist normalized audio from disk path to avoid byte-buffer round trips.
            storage.put_from_path(audio_key, normalized_path)

            if (
                settings.delete_blobs_after_success
                and job.source_type == "upload"
                and source_key
            ):
                storage.delete(source_key)

        assert audio_key is not None, "audio_key must be set after processing"

        if is_cancelled():
            try:
                storage.delete(audio_key)
            except Exception:
                logger.exception("failed to cleanup normalized blob for cancelled job %s", job_id)
            return _cancelled_result(job_id)

        # Finalize success in one DB update so API/UI sees a consistent terminal state.
        updated = repo.update_job_status(
            session,
            uid,
            JobStatus.SUCCEEDED,
            transcript=transcript,
            storage_key=audio_key,
            error=None,  # clear any previous error
            progress=100,
            stage=None,
        )
        if updated is None:
            logger.error("job vanished after RUNNING: %s", job_id)
            return {"job_id": job_id, "status": "error", "detail": "job not found"}
        if updated.status == JobStatus.CANCELLED:
            return _cancelled_result(job_id)
        if updated.status == JobStatus.FAILED:
            return {"job_id": job_id, "status": "failed", "detail": "processing failed"}
        if updated.status != JobStatus.SUCCEEDED:
            logger.warning(
                "unexpected terminal status %s for %s after success update",
                updated.status,
                job_id,
            )
            return {"job_id": job_id, "status": "error", "detail": "unexpected job state"}

        elapsed = _elapsed_ms(t0)
        logger.info(
            "job %s outcome=succeeded duration_ms=%d", job_id, elapsed,
            extra={"job_id": job_id, "outcome": "succeeded", "duration_ms": elapsed},
        )
        return {"job_id": job_id, "status": "succeeded"}
    except SoftTimeLimitExceeded:
        # Celery soft timeout: record deterministic FAILED status for clients.
        elapsed = _elapsed_ms(t0)
        logger.warning(
            "job %s outcome=timeout duration_ms=%d", job_id, elapsed,
            extra={"job_id": job_id, "outcome": "timeout", "duration_ms": elapsed},
        )
        try:
            live = repo.get_job(session, uid)
            if live is not None and live.status == JobStatus.CANCELLED:
                return _cancelled_result(job_id)
            repo.update_job_status(
                session, uid, JobStatus.FAILED,
                error="exceeded time limit",
                progress=None, stage=None,
            )
        except Exception:
            logger.exception("failed to mark job %s as FAILED after timeout", job_id)
        return {"job_id": job_id, "status": "failed", "detail": "exceeded time limit"}
    except Exception as exc:
        # Any unexpected error maps to a safe public message and terminal FAILED state.
        elapsed = _elapsed_ms(t0)
        logger.exception(
            "job %s outcome=failed duration_ms=%d", job_id, elapsed,
            extra={"job_id": job_id, "outcome": "failed", "duration_ms": elapsed},
        )
        try:
            live = repo.get_job(session, uid)
            if live is not None and live.status == JobStatus.CANCELLED:
                return _cancelled_result(job_id)
        except Exception:
            logger.exception("cancel check failed for job %s", job_id)
        safe_msg = public_job_error_message(exc)
        try:
            fail = repo.get_job(session, uid)
            if fail is not None and fail.status == JobStatus.CANCELLED:
                return _cancelled_result(job_id)
            repo.update_job_status(
                session,
                uid,
                JobStatus.FAILED,
                error=safe_msg,
                progress=None,
                stage=None,
            )
        except Exception:
            logger.exception("failed to mark job %s as FAILED", job_id)
        return {"job_id": job_id, "status": "failed", "detail": safe_msg}
    finally:
        if session is not None:
            session.close()
