"""Whisper transcription via openai-whisper (optional dependency: pip install -e '.[ml]')."""

from __future__ import annotations

from pathlib import Path
from typing import Any

# One loaded model per model_name per worker process (avoids reload on every job).
_MODEL_CACHE: dict[str, Any] = {}


def reset_model_cache_for_tests() -> None:
    """Clear in-memory model cache (tests only)."""
    _MODEL_CACHE.clear()


def transcribe(audio_path: Path, model_name: str = "tiny") -> str:
    """Transcribe a normalized audio file; returns stripped text."""
    import whisper

    if model_name not in _MODEL_CACHE:
        _MODEL_CACHE[model_name] = whisper.load_model(model_name)
    model = _MODEL_CACHE[model_name]
    result = model.transcribe(str(audio_path))
    text = result.get("text") if isinstance(result, dict) else ""
    return (text or "").strip()
