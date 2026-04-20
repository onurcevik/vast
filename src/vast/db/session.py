from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from vast.config import get_settings

# Process-local caches; initialized lazily on first use.
_engine = None
_session_factory: sessionmaker[Session] | None = None


def _get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {}
        if settings.database_url.startswith("sqlite"):
            # Allow the same SQLite connection to be used across threads.
            connect_args["check_same_thread"] = False
        _engine = create_engine(settings.database_url, connect_args=connect_args)
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        # Keep attributes available after commit for API serialization/use.
        _session_factory = sessionmaker(bind=_get_engine(), expire_on_commit=False)
    return _session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a session and closes it after the request."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def reset_engine() -> None:
    """Test helper: drop cached engine/factory so the next call picks up new settings."""
    global _engine, _session_factory
    if _engine is not None:
        # Dispose closes pooled connections; it does not drop schema or data.
        _engine.dispose()
    _engine = None
    _session_factory = None
