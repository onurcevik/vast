import pytest

from vast.storage.local import LocalBlobStorage


def test_put_from_path(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"data")
    store = LocalBlobStorage(tmp_path / "blobs")
    store.put_from_path("x/y.bin", src)
    assert store.get("x/y.bin") == b"data"


def test_put_get_delete(tmp_path):
    store = LocalBlobStorage(tmp_path / "blobs")
    store.put("a/b.txt", b"hello")
    assert store.exists("a/b.txt")
    assert store.get("a/b.txt") == b"hello"
    store.delete("a/b.txt")
    assert not store.exists("a/b.txt")
    # nested key: empty parent dir removed under root
    assert not (tmp_path / "blobs" / "a").exists()


def test_delete_removes_empty_nested_dirs(tmp_path):
    root = tmp_path / "blobs"
    store = LocalBlobStorage(root)
    store.put("jobid/audio.wav", b"wav")
    assert (root / "jobid" / "audio.wav").exists()
    store.delete("jobid/audio.wav")
    assert not (root / "jobid").exists()


def test_get_missing(tmp_path):
    store = LocalBlobStorage(tmp_path / "blobs")
    with pytest.raises(FileNotFoundError):
        store.get("nope.bin")


def test_unsafe_key(tmp_path):
    store = LocalBlobStorage(tmp_path / "blobs")
    with pytest.raises(ValueError, match="unsafe"):
        store.put("../../abc/bcd", b"bad")


def test_absolute_key(tmp_path):
    store = LocalBlobStorage(tmp_path / "blobs")
    with pytest.raises(ValueError, match="unsafe"):
        store.put("/abc/bcd", b"bad")


def test_empty_key(tmp_path):
    store = LocalBlobStorage(tmp_path / "blobs")
    with pytest.raises(ValueError, match="empty"):
        store.put("", b"x")
    with pytest.raises(ValueError, match="empty"):
        store.put("   ", b"x")
