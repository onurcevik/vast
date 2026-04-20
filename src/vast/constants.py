"""Shared constants and typed literals used across API, services, and persistence."""

from typing import Literal, get_args

SourceType = Literal["upload", "url"]

SOURCE_TYPES: frozenset[str] = frozenset(get_args(SourceType))
ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
    {".mp4", ".mp3", ".wav", ".m4a", ".webm", ".mov", ".ogg", ".flac", ".aac"}
)
