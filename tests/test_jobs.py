import uuid
from pathlib import Path
from unittest.mock import MagicMock

import pytest


@pytest.fixture(autouse=True)
def _mock_external_tools(monkeypatch):
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "mock transcript",
    )
    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )


def test_create_job_returns_queued(client, tiny_wav_bytes):
    """POST /jobs/upload returns the job immediately."""
    resp = client.post(
        "/jobs/upload",
        files={"file": ("test.wav", tiny_wav_bytes, "audio/wav")},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["source_ref"] == "test.wav"
    assert body["source_type"] == "upload"
    assert "id" in body


def test_job_lifecycle(client, tiny_wav_bytes):
    """Create then fetch — eager task should have completed by the time we GET."""
    create_resp = client.post(
        "/jobs/upload",
        files={"file": ("a.wav", tiny_wav_bytes, "audio/wav")},
    )
    job_id = create_resp.json()["id"]

    get_resp = client.get(f"/jobs/{job_id}")
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["status"] == "succeeded"
    assert body["transcript"] == "mock transcript"


def test_create_job_url(client, monkeypatch):
    monkeypatch.setattr("vast.services.security.validate_url", lambda _: None)
    monkeypatch.setattr(
        "vast.services.media.download_from_url",
        lambda _url, dest, _max: Path(dest).write_bytes(b"raw") or Path(dest),
    )
    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav") or Path(out),
    )
    resp = client.post(
        "/jobs",
        json={"source_type": "url", "source_ref": "https://example.com/audio.mp3"},
    )
    assert resp.status_code == 201
    assert resp.json()["source_type"] == "url"


def test_create_job_invalid_source_type(client):
    resp = client.post("/jobs", json={"source_type": "ftp", "source_ref": "x"})
    assert resp.status_code == 422


def test_create_job_upload_rejected_on_json_endpoint(client):
    resp = client.post("/jobs", json={"source_type": "upload", "source_ref": "x.wav"})
    assert resp.status_code == 400


def test_get_job_not_found(client):
    resp = client.get(f"/jobs/{uuid.uuid4()}")
    assert resp.status_code == 404


def test_list_jobs(client, tiny_wav_bytes):
    client.post("/jobs/upload", files={"file": ("1.wav", tiny_wav_bytes, "audio/wav")})
    client.post("/jobs/upload", files={"file": ("2.wav", tiny_wav_bytes, "audio/wav")})
    resp = client.get("/jobs")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


def test_list_jobs_limit_too_large(client):
    resp = client.get("/jobs", params={"limit": 101})
    assert resp.status_code == 422


def test_post_cancel_queued_job(client, monkeypatch):
    """Cancel before worker runs: delay mocked so job stays queued."""
    monkeypatch.setattr(
        "vast.tasks.transcribe.process_job.delay",
        lambda *_a, **_k: MagicMock(id="fake-celery-task-id"),
    )
    monkeypatch.setattr("vast.services.security.validate_url", lambda _: None)
    create = client.post(
        "/jobs",
        json={"source_type": "url", "source_ref": "https://example.com/x.wav"},
    )
    assert create.status_code == 201
    job_id = create.json()["id"]
    cancel = client.post(f"/jobs/{job_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "cancelled"
    assert cancel.json()["error"] == "cancelled"


def test_post_cancel_idempotent_succeeded(client, tiny_wav_bytes):
    """Cancelling a finished job leaves status unchanged."""
    create = client.post(
        "/jobs/upload",
        files={"file": ("done.wav", tiny_wav_bytes, "audio/wav")},
    )
    job_id = create.json()["id"]
    get_resp = client.get(f"/jobs/{job_id}")
    assert get_resp.json()["status"] == "succeeded"
    cancel = client.post(f"/jobs/{job_id}/cancel")
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "succeeded"


def test_delete_job(client, tiny_wav_bytes):
    create = client.post(
        "/jobs/upload",
        files={"file": ("del.wav", tiny_wav_bytes, "audio/wav")},
    )
    job_id = create.json()["id"]
    del_resp = client.delete(f"/jobs/{job_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/jobs/{job_id}").status_code == 404


def test_delete_job_not_found(client):
    assert client.delete(f"/jobs/{uuid.uuid4()}").status_code == 404
