import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from vast.constants import SourceType
from vast.db.models import JobStatus


def _utc_iso_z(dt: datetime) -> str:
    """RFC 3339 UTC with Z — unambiguous for JSON clients (no local-time Date.parse bugs)."""
    u = dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)
    u = u.astimezone(UTC)
    return u.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class JobCreate(BaseModel):
    source_type: SourceType
    source_ref: str = Field(..., min_length=1, max_length=2048)


class JobOut(BaseModel):
    id: uuid.UUID
    status: JobStatus
    source_type: SourceType
    source_ref: str
    transcript: str | None = None
    error: str | None = None
    progress: int | None = None
    stage: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @field_serializer("created_at", "updated_at", "started_at", "finished_at")
    def _serialize_utc(self, v: datetime | None) -> str | None:
        if v is None:
            return None
        return _utc_iso_z(v)

