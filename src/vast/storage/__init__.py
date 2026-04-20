from vast.config import get_settings
from vast.storage.base import BlobStorage
from vast.storage.local import LocalBlobStorage

_storage: BlobStorage | None = None


def get_storage() -> BlobStorage:
    global _storage
    if _storage is None:
        _storage = LocalBlobStorage(get_settings().storage_path)
    return _storage


def reset_storage() -> None:
    """Test helper: drop cached storage so the next call picks up new settings."""
    global _storage
    _storage = None
