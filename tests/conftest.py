import wave
from collections.abc import Generator
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import vast.db.session as session_mod
from vast.config import Settings, override_settings
from vast.db.models import Base
from vast.db.session import get_db, reset_engine
from vast.storage import reset_storage


@pytest.fixture(autouse=True)
def _app_env(tmp_path) -> Generator[None, None, None]:
    """Per-test isolated DB (in-memory, shared connection) and storage dir."""
    blobs_dir = tmp_path / "blobs"
    blobs_dir.mkdir()
    settings = Settings(
        database_url="sqlite://",
        redis_url="redis://localhost:6379/0",
        storage_root=str(blobs_dir),
        delete_blobs_after_success=True,
        max_upload_bytes=10 * 1024 * 1024,
    )
    override_settings(settings)
    reset_storage()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    session_mod._engine = engine
    session_mod._session_factory = factory

    yield

    Base.metadata.drop_all(engine)
    engine.dispose()
    reset_engine()
    reset_storage()
    override_settings(Settings())


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    session = session_mod.get_session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def celery_eager():
    """Enable eager (in-process) task execution and disable Redis backend."""
    from vast.tasks.celery_app import celery

    celery.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
        result_backend="cache+memory://",
    )
    yield celery
    celery.conf.update(
        task_always_eager=False,
        task_eager_propagates=False,
        result_backend="redis://localhost:6379/0",
    )


@pytest.fixture()
def client(db_session: Session, celery_eager) -> Generator[TestClient, None, None]:
    from vast.api.app import create_app

    app = create_app()

    def _override_get_db():
        db_session.expire_all()
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def tiny_wav_bytes() -> bytes:
    buf = BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()
