import shutil
import socket
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import pytest

from vast.services.media import download_from_url, normalize_audio


def test_download_from_url_streams_and_limits(tmp_path, monkeypatch):
    monkeypatch.setattr("vast.services.security.validate_url", lambda _: None)
    monkeypatch.setattr("vast.services.security.validate_extension", lambda _: None)

    response = MagicMock()
    response.raise_for_status.return_value = None
    response.url = "https://example.com/a.wav"
    response.headers = {"content-length": "4"}
    response.iter_bytes.return_value = [b"ab", b"cd"]

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value = response
    stream_cm.__exit__.return_value = False

    client_cm = MagicMock()
    client_cm.__enter__.return_value.stream.return_value = stream_cm
    client_cm.__exit__.return_value = False

    with patch("httpx.Client", return_value=client_cm):
        out = download_from_url("https://example.com/a.wav", tmp_path / "a.wav", 10)
    assert out.exists()
    assert out.read_bytes() == b"abcd"


def test_download_from_url_rejects_large_content_length(tmp_path, monkeypatch):
    monkeypatch.setattr("vast.services.security.validate_url", lambda _: None)
    monkeypatch.setattr("vast.services.security.validate_extension", lambda _: None)

    response = MagicMock()
    response.raise_for_status.return_value = None
    response.url = "https://example.com/a.wav"
    response.headers = {"content-length": "100"}
    response.iter_bytes.return_value = [b"abc"]

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value = response
    stream_cm.__exit__.return_value = False
    client_cm = MagicMock()
    client_cm.__enter__.return_value.stream.return_value = stream_cm
    client_cm.__exit__.return_value = False

    with patch("httpx.Client", return_value=client_cm):
        with pytest.raises(ValueError, match="file too large"):
            download_from_url("https://example.com/a.wav", tmp_path / "a.wav", 10)


def test_download_from_url_rejects_final_url_after_redirect(tmp_path, monkeypatch):
    """SSRF: final URL after redirects must pass validate_url (not only the original)."""
    monkeypatch.setattr("vast.services.security.validate_extension", lambda _: None)

    def _fake_getaddrinfo(host, *args, **kwargs):
        ip = {"example.com": "93.184.216.34", "127.0.0.1": "127.0.0.1"}.get(host, host)
        family = socket.AF_INET
        return [(family, 0, 0, "", (ip, 0))]

    monkeypatch.setattr("socket.getaddrinfo", _fake_getaddrinfo)

    response = MagicMock()
    response.raise_for_status.return_value = None
    response.url = "http://127.0.0.1:8080/internal.wav"
    response.headers = {"content-length": "4"}
    response.iter_bytes.return_value = [b"xxxx"]

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value = response
    stream_cm.__exit__.return_value = False
    client_cm = MagicMock()
    client_cm.__enter__.return_value.stream.return_value = stream_cm
    client_cm.__exit__.return_value = False

    with patch("httpx.Client", return_value=client_cm):
        with pytest.raises(ValueError, match="internal addresses"):
            download_from_url("https://example.com/a.wav", tmp_path / "a.wav", 100)


def test_download_from_url_reports_http_403(tmp_path, monkeypatch):
    monkeypatch.setattr("vast.services.security.validate_url", lambda _: None)

    request = httpx.Request("GET", "https://example.com/a.wav")
    response = httpx.Response(
        403, request=request, headers={"content-type": "audio/ogg"}
    )
    response.raise_for_status = MagicMock(
        side_effect=httpx.HTTPStatusError(
            "forbidden", request=request, response=response
        )
    )

    stream_cm = MagicMock()
    stream_cm.__enter__.return_value = response
    stream_cm.__exit__.return_value = False
    client_cm = MagicMock()
    client_cm.__enter__.return_value.stream.return_value = stream_cm
    client_cm.__exit__.return_value = False

    with patch("httpx.Client", return_value=client_cm):
        with pytest.raises(
            ValueError, match="source server denied automated download"
        ):
            download_from_url("https://example.com/a.wav", tmp_path / "a.wav", 100)


def test_normalize_audio_failure(tmp_path):
    with pytest.raises(RuntimeError):
        normalize_audio(Path("does-not-exist.wav"), tmp_path / "out.wav")


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe not installed",
)
def test_normalize_audio_rejects_video_only(tmp_path):
    video = tmp_path / "silent.avi"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=160x120",
            "-c:v",
            "mjpeg",
            "-an",
            str(video),
        ],
        check=True,
        capture_output=True,
    )
    with pytest.raises(ValueError, match="no audio track"):
        normalize_audio(video, tmp_path / "out.wav")
