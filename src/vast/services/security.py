import ipaddress
import re
import socket
import uuid
from pathlib import Path
from urllib.parse import urlparse

from vast.constants import ALLOWED_EXTENSIONS


def validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("only http/https URLs are allowed")
    if not parsed.hostname:
        raise ValueError("url hostname is required")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None, proto=socket.IPPROTO_TCP)
    except OSError as exc:
        raise ValueError("unable to resolve hostname") from exc
    if not infos:
        raise ValueError("unable to resolve hostname")
    # Validate every resolved address to block mixed public/private DNS answers.
    for _, _, _, _, sockaddr in infos:
        ip = sockaddr[0]
        addr = ipaddress.ip_address(ip)
        if (
            addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_reserved
        ):
            raise ValueError("internal addresses are not allowed")


def validate_extension(filename: str) -> None:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"unsupported file type: {ext or 'none'}")


def safe_storage_key(filename: str) -> str:
    name = Path(filename or "upload.bin").name
    safe_name = re.sub(r"[^\w\-.]", "_", name)
    return f"{uuid.uuid4()}/{safe_name}"
