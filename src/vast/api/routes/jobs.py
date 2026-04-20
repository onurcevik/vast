import os
import tempfile
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session
from starlette.responses import Response

from vast.api.schemas import JobCreate, JobOut
from vast.config import get_settings
from vast.db.session import get_db
from vast.services import job_service, security

router = APIRouter(prefix="/jobs", tags=["jobs"])

_MAX_LIST_LIMIT = 100
_MAX_LIST_OFFSET = 1_000_000


@router.post("", response_model=JobOut, status_code=201)
def create_job(body: JobCreate, db: Session = Depends(get_db)) -> JobOut:
    """Create a URL-sourced transcription job and enqueue it for processing."""
    try:
        if body.source_type == "upload":
            raise ValueError("use /jobs/upload for upload sources")
        if body.source_type == "url":
            security.validate_url(body.source_ref)
        job = job_service.create_job(
            db, source_type=body.source_type, source_ref=body.source_ref
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JobOut.model_validate(job)


@router.post("/upload", response_model=JobOut, status_code=201)
def upload_job(file: UploadFile = File(...), db: Session = Depends(get_db)) -> JobOut:
    """Accept a file upload, stream it to a temp file, then create and enqueue a job."""
    settings = get_settings()
    tmp_path: Path | None = None
    try:
        security.validate_extension(file.filename or "")
        fd, tmp_name = tempfile.mkstemp(prefix="vast-upload-", suffix=".bin")
        os.close(fd)
        tmp_path = Path(tmp_name)
        total = 0
        with tmp_path.open("wb") as out:
            while True:
                chunk = file.file.read(8192) # read 8KB chunks from the file
                if not chunk:
                    break
                total += len(chunk)
                if total > settings.max_upload_bytes:
                    raise HTTPException(status_code=413, detail="file too large")
                out.write(chunk)
        if total == 0:
            raise HTTPException(status_code=400, detail="empty upload")
        key = security.safe_storage_key(file.filename or "upload.bin")
        job = job_service.create_upload_job(
            db,
            source_ref=file.filename or "upload.bin",
            storage_key=key,
            file_path=tmp_path,
        )
        return JobOut.model_validate(job)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        file.file.close()
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@router.post("/{job_id}/cancel", response_model=JobOut)
def cancel_job_endpoint(job_id: uuid.UUID, db: Session = Depends(get_db)) -> JobOut:
    """Cancel a queued or running job. Idempotent for already-terminal jobs."""
    job = job_service.cancel_job(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return JobOut.model_validate(job)


@router.get("", response_model=list[JobOut])
def list_jobs(
    limit: Annotated[int, Query(ge=1, le=_MAX_LIST_LIMIT)] = 50,
    offset: Annotated[int, Query(ge=0, le=_MAX_LIST_OFFSET)] = 0,
    db: Session = Depends(get_db),
) -> list[JobOut]:
    """Return jobs ordered by creation time descending, with pagination."""
    jobs = job_service.list_jobs(db, limit=limit, offset=offset)
    return [JobOut.model_validate(j) for j in jobs]


@router.get("/{job_id}", response_model=JobOut)
def get_job(job_id: uuid.UUID, db: Session = Depends(get_db)) -> JobOut:
    """Fetch a single job by ID."""
    job = job_service.get_job(db, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return JobOut.model_validate(job)


@router.delete("/{job_id}", status_code=204)
def delete_job_endpoint(job_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    """Delete a job and its associated blobs permanently."""
    if not job_service.delete_job(db, job_id):
        raise HTTPException(status_code=404, detail="job not found")
    return Response(status_code=204)
