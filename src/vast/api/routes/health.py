import logging

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from vast.config import get_settings
from vast.db.session import get_session_factory

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
def health() -> dict:
    """Liveness probe — always 200 if the process is up."""
    return {"status": "ok"}


@router.get("/ready")
def ready() -> dict:
    """Readiness probe — checks DB, Redis, and storage writability."""
    settings = get_settings()
    components: dict[str, str] = {}

    try:
        with get_session_factory()() as session:
            session.execute(text("SELECT 1"))
        components["database"] = "ok"
    except Exception:
        logger.warning("readiness check failed: database", exc_info=True)
        components["database"] = "error"

    try:
        import redis

        redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2).ping()
        components["redis"] = "ok"
    except Exception:
        logger.warning("readiness check failed: redis", exc_info=True)
        components["redis"] = "error"

    try:
        if not settings.storage_path.is_dir():
            components["storage"] = "error"
        else:
            probe = settings.storage_path / ".vast-ready-probe"
            probe.write_bytes(b"ok")
            probe.unlink()
            components["storage"] = "ok"
    except Exception:
        logger.warning("readiness check failed: storage", exc_info=True)
        components["storage"] = "error"

    if any(v != "ok" for v in components.values()):
        raise HTTPException(
            status_code=503,
            detail={"status": "unhealthy", "components": components},
        )
    return {"status": "ok", "components": components}
