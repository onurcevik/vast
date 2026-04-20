import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from celery.exceptions import SoftTimeLimitExceeded

from vast.db import repository as repo
from vast.db.models import JobStatus
from vast.storage import get_storage


def test_process_job_upload_success(db_session, celery_eager, tmp_path, monkeypatch):
    from vast.tasks.transcribe import process_job

    storage = get_storage()
    storage.put("uploads/source.wav", b"dummy")
    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="test.wav",
        storage_key="uploads/source.wav",
    )

    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "mock transcript",
    )

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "succeeded"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated.status == JobStatus.SUCCEEDED
    assert updated.transcript == "mock transcript"
    assert updated.storage_key.endswith("/audio.wav")


def test_process_job_invalid_uuid(db_session, celery_eager):
    from vast.tasks.transcribe import process_job

    result = process_job.apply(args=["not-a-uuid"])
    assert result.result["status"] == "error"


def test_process_job_missing_job(db_session, celery_eager):
    from vast.tasks.transcribe import process_job

    missing_id = str(uuid.uuid4())
    result = process_job.apply(args=[missing_id])
    assert result.result["status"] == "error"
    assert result.result["detail"] == "job not found"


def test_process_job_url_success(db_session, celery_eager, monkeypatch):
    from vast.tasks.transcribe import process_job

    job = repo.create_job(
        db_session,
        source_type="url",
        source_ref="https://example.com/source.wav",
    )
    monkeypatch.setattr(
        "vast.services.media.download_from_url",
        lambda _url, dest, _max: Path(dest).write_bytes(b"raw") or Path(dest),
    )
    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "mock transcript",
    )

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "succeeded"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated.transcript == "mock transcript"


def test_process_job_cancelled_before_start(db_session, celery_eager):
    from vast.tasks.transcribe import process_job

    job = repo.create_job(
        db_session,
        source_type="url",
        source_ref="https://example.com/x.wav",
    )
    repo.mark_job_cancelled(db_session, job.id, error="cancelled")
    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "cancelled"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated.status == JobStatus.CANCELLED


def test_process_job_upload_missing_source_sets_failed(db_session, celery_eager):
    from vast.tasks.transcribe import process_job

    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="test.wav",
        storage_key="missing.wav",
    )
    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "failed"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated.status == JobStatus.FAILED
    assert updated.error == "file or storage error"


def test_celery_task_annotations_match_settings():
    """Time limits in Celery task annotations reflect current settings values."""
    from vast.config import get_settings
    from vast.tasks.celery_app import celery

    settings = get_settings()
    annotations = celery.conf.task_annotations
    entry = annotations["vast.process_job"]
    assert entry["time_limit"] == settings.celery_task_time_limit
    assert entry["soft_time_limit"] == settings.celery_task_soft_time_limit


def test_process_job_soft_time_limit(db_session, celery_eager, monkeypatch):
    """SoftTimeLimitExceeded during processing marks the job failed with a clear error."""
    from vast.tasks.transcribe import process_job

    storage = get_storage()
    storage.put("uploads/timeout.wav", b"dummy")
    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="timeout.wav",
        storage_key="uploads/timeout.wav",
    )

    def _boom(*_a, **_kw):
        raise SoftTimeLimitExceeded()

    monkeypatch.setattr("vast.services.media.normalize_audio", _boom)

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "failed"
    assert result.result["detail"] == "exceeded time limit"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated.status == JobStatus.FAILED
    assert updated.error == "exceeded time limit"


def test_process_job_returns_cancelled_when_success_update_blocked(
    db_session, celery_eager, monkeypatch
):
    from vast.tasks.transcribe import process_job

    storage = get_storage()
    storage.put("uploads/race.wav", b"dummy")
    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="race.wav",
        storage_key="uploads/race.wav",
    )

    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "race transcript",
    )

    original_update = repo.update_job_status

    def _update_with_cancel_race(session, job_id, status, **kwargs):
        if status == JobStatus.SUCCEEDED:
            repo.mark_job_cancelled(session, job_id, error="cancelled")
        return original_update(session, job_id, status, **kwargs)

    monkeypatch.setattr("vast.db.repository.update_job_status", _update_with_cancel_race)

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "cancelled"

    db_session.expire_all()
    updated = repo.get_job(db_session, job.id)
    assert updated is not None
    assert updated.status == JobStatus.CANCELLED


def test_process_job_cleans_normalized_blob_on_late_cancel(
    db_session, celery_eager, monkeypatch
):
    from vast.tasks.transcribe import process_job

    storage = get_storage()
    storage.put("uploads/late-cancel.wav", b"dummy")
    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="late-cancel.wav",
        storage_key="uploads/late-cancel.wav",
    )

    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "late cancel transcript",
    )

    original_put_from_path = storage.put_from_path
    deleted_keys: list[str] = []
    original_delete = storage.delete

    def _put_and_cancel(key, path):
        original_put_from_path(key, path)
        repo.mark_job_cancelled(db_session, job.id, error="cancelled")

    def _record_delete(key):
        deleted_keys.append(key)
        original_delete(key)

    monkeypatch.setattr(storage, "put_from_path", _put_and_cancel)
    monkeypatch.setattr(storage, "delete", _record_delete)

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "cancelled"

    normalized_key = f"{job.id}/audio.wav"
    assert normalized_key in deleted_keys
    assert not storage.exists(normalized_key)


def test_process_job_returns_failed_when_success_update_blocked_as_failed(
    db_session, celery_eager, monkeypatch
):
    from vast.tasks.transcribe import process_job

    storage = get_storage()
    storage.put("uploads/race-failed.wav", b"dummy")
    job = repo.create_job(
        db_session,
        source_type="upload",
        source_ref="race-failed.wav",
        storage_key="uploads/race-failed.wav",
    )

    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "race transcript",
    )

    original_update = repo.update_job_status

    def _update_with_failed_race(session, job_id, status, **kwargs):
        if status == JobStatus.SUCCEEDED:
            original_update(
                session, job_id, JobStatus.FAILED, error="processing failed"
            )
        return original_update(session, job_id, status, **kwargs)

    monkeypatch.setattr("vast.db.repository.update_job_status", _update_with_failed_race)

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "failed"
    assert result.result["detail"] == "processing failed"


def test_process_job_skips_when_already_running(db_session, celery_eager):
    from vast.tasks.transcribe import process_job

    job = repo.create_job(
        db_session,
        source_type="url",
        source_ref="https://example.com/already-running.wav",
    )
    repo.update_job_status(
        db_session,
        job.id,
        JobStatus.RUNNING,
        progress=20,
        stage="fetching",
    )
    running_job = repo.get_job(db_session, job.id)
    assert running_job is not None
    running_job.updated_at = datetime.now(UTC)
    db_session.commit()

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "skipped"
    assert result.result["detail"] == "already running"


def test_process_job_reclaims_stale_running(db_session, celery_eager, monkeypatch):
    from vast.tasks.transcribe import process_job

    job = repo.create_job(
        db_session,
        source_type="url",
        source_ref="https://example.com/stale-running.wav",
    )
    repo.update_job_status(
        db_session,
        job.id,
        JobStatus.RUNNING,
        progress=20,
        stage="fetching",
    )
    running_job = repo.get_job(db_session, job.id)
    assert running_job is not None
    running_job.updated_at = datetime.now(UTC) - timedelta(hours=2)
    db_session.commit()

    monkeypatch.setattr(
        "vast.services.media.download_from_url",
        lambda _url, dest, _max: Path(dest).write_bytes(b"raw") or Path(dest),
    )
    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "reclaimed transcript",
    )

    result = process_job.apply(args=[str(job.id)])
    assert result.result["status"] == "succeeded"
