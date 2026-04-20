from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _mock_whisper_for_upload_tests(monkeypatch):
    monkeypatch.setattr(
        "vast.services.transcriber.transcribe",
        lambda _path, _model: "mock transcript",
    )
    monkeypatch.setattr(
        "vast.services.media.normalize_audio",
        lambda _in, out: Path(out).write_bytes(b"wav"),
    )


def test_upload_endpoint_creates_job(client, tiny_wav_bytes):
    files = {"file": ("sample.wav", tiny_wav_bytes, "audio/wav")}
    resp = client.post("/jobs/upload", files=files)
    assert resp.status_code == 201
    body = resp.json()
    assert body["source_type"] == "upload"
    assert body["status"] == "queued"


def test_upload_endpoint_rejects_disallowed_extension(client):
    files = {"file": ("sample.exe", b"MZ", "application/octet-stream")}
    resp = client.post("/jobs/upload", files=files)
    assert resp.status_code == 400


def test_upload_endpoint_rejects_empty_upload(client):
    files = {"file": ("sample.wav", b"", "audio/wav")}
    resp = client.post("/jobs/upload", files=files)
    assert resp.status_code == 400


def test_upload_endpoint_rejects_too_large(client):
    files = {"file": ("big.wav", b"x" * (11 * 1024 * 1024), "audio/wav")}
    resp = client.post("/jobs/upload", files=files)
    assert resp.status_code == 413
