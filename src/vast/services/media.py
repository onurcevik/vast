import subprocess
from pathlib import Path
from urllib.parse import urlparse

import httpx

from vast.services import security

_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_HTTP_HEADERS = {
    "User-Agent": "VAST/0.1",
    "Accept": "audio/*,video/*,application/octet-stream;q=0.9,*/*;q=0.8",
}


def download_from_url(url: str, dest: Path, max_bytes: int) -> Path:
    security.validate_url(url)
    with httpx.Client(
        follow_redirects=True, timeout=_HTTP_TIMEOUT, headers=_HTTP_HEADERS
    ) as client:
        with client.stream("GET", url) as response:
            # Re-validate after redirects before status/body handling (SSRF).
            security.validate_url(str(response.url))
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code == 403:
                    raise ValueError(
                        "source server denied automated download (HTTP 403)"
                    ) from exc
                raise ValueError(f"source server returned HTTP {code}") from exc

            parsed = urlparse(str(response.url))
            security.validate_extension(parsed.path)

            content_length_str = response.headers.get("content-length")
            if content_length_str and content_length_str.isdigit():
                if int(content_length_str) > max_bytes:
                    raise ValueError("file too large")
            content_type = response.headers.get("content-type", "").lower()
            if content_type and not (
                content_type.startswith("audio/")
                or content_type.startswith("video/")
                or content_type.startswith("application/octet-stream")
            ):
                raise ValueError("unsupported content type")

            total = 0
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                with dest.open("wb") as f:
                    for chunk in response.iter_bytes(chunk_size=8192):
                        total += len(chunk)
                        if total > max_bytes:
                            raise ValueError("file too large")
                        f.write(chunk)
            except BaseException:
                # Don't leave a partial file on disk after a failed download.
                dest.unlink(missing_ok=True)
                raise
    return dest


def _has_audio_stream(input_path: Path, timeout: int) -> bool:
    """Return True if the container has at least one audio stream."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(input_path),
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        err = (proc.stderr or "").strip() or (proc.stdout or "").strip()
        raise RuntimeError(err or "ffprobe failed")
    return bool(proc.stdout.strip())


def normalize_audio(input_path: Path, output_path: Path) -> Path:
    from vast.config import get_settings

    # Reuse the same timeout budget for stream probing and conversion.
    timeout = get_settings().ffmpeg_timeout_seconds
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Fail fast with a clear message before invoking a full ffmpeg transcode.
    if not _has_audio_stream(input_path, timeout):
        raise ValueError("no audio track in file")
    try:
        subprocess.run(
            [
                "ffmpeg",
                "-hide_banner",
                "-i",
                str(input_path),
                # Keep audio only; pick first audio stream and normalize for ASR.
                "-vn",
                "-map",
                "0:a:0",
                "-ar",
                "16000",
                "-ac",
                "1",
                "-f",
                "wav",
                "-y",
                str(output_path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        # Surface a stable, user-facing error instead of Python subprocess details.
        raise RuntimeError("ffmpeg timed out") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(exc.stderr.strip() or "ffmpeg failed") from exc
    return output_path
