"""Upload validation shared by notice and campus attachments."""
from __future__ import annotations

import hashlib
import io
import socket
import struct
from pathlib import Path

from fastapi import HTTPException

from backend.config import settings

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
DOCUMENT_EXTENSIONS = {".pdf"}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | DOCUMENT_EXTENSIONS

SIGNATURES = {
    ".png": b"\x89PNG\r\n\x1a\n",
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".pdf": b"%PDF-",
}
CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
}


def safe_original_name(name: str | None) -> str:
    base = Path(name or "upload").name
    cleaned = "".join(ch for ch in base if ch.isalnum() or ch in "._- ").strip()
    return (cleaned or "upload")[:255]


def scan_for_malware(content: bytes) -> None:
    """Optional ClamAV INSTREAM scan.

    When MALWARE_SCAN_ENABLED is true the upload fails closed: if the scanner is
    not reachable, no file is written. This is documented in DEPLOYMENT.md.
    """
    if not settings.MALWARE_SCAN_ENABLED:
        return
    if not settings.CLAMAV_HOST:
        raise HTTPException(503, "Malware scanner is enabled but not configured")
    try:
        with socket.create_connection(
            (settings.CLAMAV_HOST, settings.CLAMAV_PORT),
            timeout=settings.CLAMAV_TIMEOUT_SECONDS,
        ) as sock:
            sock.sendall(b"zINSTREAM\0")
            for offset in range(0, len(content), 65536):
                chunk = content[offset:offset + 65536]
                sock.sendall(struct.pack("!I", len(chunk)) + chunk)
            sock.sendall(struct.pack("!I", 0))
            result = sock.recv(1024).decode("utf-8", "replace")
    except OSError:
        raise HTTPException(503, "Malware scanner unavailable; upload rejected")
    if "FOUND" in result:
        raise HTTPException(400, "Upload rejected by malware scanner")


def validate_upload(content: bytes, extension: str) -> tuple[bytes, dict]:
    ext = extension.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Unsupported file format. Allowed: PDF, JPG, JPEG, PNG.")
    if not content:
        raise HTTPException(400, "Empty file")
    if len(content) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File size exceeds the 10 MB limit")
    if not content.startswith(SIGNATURES[ext]):
        raise HTTPException(400, "File content does not match its extension")

    metadata = {
        "content_type": CONTENT_TYPES[ext],
        "sha256": hashlib.sha256(content).hexdigest(),
    }

    if ext in DOCUMENT_EXTENSIONS:
        if b"%%EOF" not in content[-2048:]:
            raise HTTPException(400, "Invalid or truncated PDF")
        lowered = content.lower()
        for marker in (b"/javascript", b"/js", b"/launch"):
            if marker in lowered:
                raise HTTPException(400, "PDF contains active content and was rejected")
        scan_for_malware(content)
        return content, metadata

    # Decode, bound the pixel count, strip metadata and re-encode every image.
    from PIL import Image, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(content)) as probe:
            if probe.width * probe.height > 20_000_000:
                raise HTTPException(400, "Image dimensions are too large")
            expected = "PNG" if ext == ".png" else "JPEG"
            if (probe.format or "").upper() != expected:
                raise HTTPException(400, "Image format does not match its extension")
            probe.verify()
        with Image.open(io.BytesIO(content)) as image:
            image = image.convert("RGB")
            output = io.BytesIO()
            if ext == ".png":
                image.save(output, format="PNG", optimize=True)
            else:
                image.save(output, format="JPEG", quality=86, optimize=True)
            sanitized = output.getvalue()
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError):
        raise HTTPException(400, "Invalid image file")

    if len(sanitized) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(400, "Processed image exceeds the 10 MB limit")
    scan_for_malware(sanitized)
    metadata["sha256"] = hashlib.sha256(sanitized).hexdigest()
    return sanitized, metadata
