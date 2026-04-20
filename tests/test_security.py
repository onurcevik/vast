import socket

import pytest

from vast.services import security


def test_validate_url_accepts_public_host(monkeypatch):
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, 0, 0, "", ("93.184.216.34", 0))],
    )
    security.validate_url("https://example.com/audio.wav")


@pytest.mark.parametrize(
    ("url", "resolved"),
    [
        ("http://169.254.169.254/meta", "169.254.169.254"),
        ("http://127.0.0.1:8000", "127.0.0.1"),
        ("http://10.0.0.1", "10.0.0.1"),
    ],
)
def test_validate_url_rejects_internal(monkeypatch, url, resolved):
    family = socket.AF_INET6 if ":" in resolved else socket.AF_INET
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *_a, **_kw: [(family, 0, 0, "", (resolved, 0))],
    )
    with pytest.raises(ValueError, match="internal"):
        security.validate_url(url)


def test_validate_url_rejects_ipv6_loopback(monkeypatch):
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET6, 0, 0, "", ("::1", 0))],
    )
    with pytest.raises(ValueError, match="internal"):
        security.validate_url("https://example.com/audio.wav")


def test_validate_url_rejects_reserved_range(monkeypatch):
    monkeypatch.setattr(
        "socket.getaddrinfo",
        lambda *_a, **_kw: [(socket.AF_INET, 0, 0, "", ("240.0.0.1", 0))],
    )
    with pytest.raises(ValueError, match="internal"):
        security.validate_url("https://example.com/audio.wav")


def test_validate_url_rejects_non_http_scheme():
    with pytest.raises(ValueError, match="http/https"):
        security.validate_url("file:///etc/passwd")


def test_validate_extension():
    security.validate_extension("x.wav")
    with pytest.raises(ValueError, match="unsupported"):
        security.validate_extension("x.exe")


def test_safe_storage_key():
    key = security.safe_storage_key("../../bad file?.wav")
    assert ".." not in key
    assert "/" in key
    assert key.endswith("bad_file_.wav")
