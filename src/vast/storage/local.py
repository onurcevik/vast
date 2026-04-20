import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath


class LocalBlobStorage:
    """Filesystem-backed blob storage. Keys are posix-style relative paths."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        if not key or not key.strip():
            raise ValueError("empty storage key")
        safe = PurePosixPath(key)
        if safe.is_absolute() or ".." in safe.parts:
            raise ValueError(f"unsafe storage key: {key}")
        return self._root / safe

    def put(self, key: str, data: bytes) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._tmp_path(path)
        try:
            tmp_path.write_bytes(data)
            os.replace(tmp_path, path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def put_from_path(self, key: str, path: Path) -> None:
        dest = self._resolve(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self._tmp_path(dest)
        try:
            shutil.copyfile(path, tmp_path)
            os.replace(tmp_path, dest)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

    def get(self, key: str) -> bytes:
        path = self._resolve(key)
        if not path.exists():
            raise FileNotFoundError(f"blob not found: {key}")
        return path.read_bytes()

    def get_path(self, key: str) -> Path:
        path = self._resolve(key)
        if not path.exists():
            raise FileNotFoundError(f"blob not found: {key}")
        return path

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        if not path.exists():
            return
        os.remove(path)
        self._remove_empty_parents(path)

    def _remove_empty_parents(self, removed_file: Path) -> None:
        """Remove empty directories from blob parent up to (but not including) storage root."""
        root = self._root.resolve()
        parent = removed_file.parent
        while True:
            try:
                rp = parent.resolve()
            except OSError:
                break
            if rp == root:
                break
            try:
                rp.relative_to(root)
            except ValueError:
                break
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent

    def exists(self, key: str) -> bool:
        return self._resolve(key).exists()

    def _tmp_path(self, dest: Path) -> Path:
        fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", dir=dest.parent)
        os.close(fd)
        return Path(tmp_name)
