
import logging
import re
from pathlib import Path

import httpx
from fastapi import HTTPException
from fastapi.responses import Response

from backend.config import settings
from backend.uploader import CONTENT_TYPES


logger = logging.getLogger(__name__)


# ==========================================================
# Storage Configuration
# ==========================================================

def cloud_configured() -> bool:

    url = settings.SUPABASE_URL.strip()
    key = settings.SUPABASE_SECRET_KEY.strip()

    if bool(url) != bool(key):
        raise HTTPException(
            status_code=503,
            detail="Incomplete Supabase Storage configuration"
        )

    return bool(url and key)


# ==========================================================
# Filename Validation
# ==========================================================

def validate_filename(name: str) -> None:

    if not re.fullmatch(
        r"[a-f0-9]{32}\.(pdf|png|jpg|jpeg)",
        name
    ):
        raise HTTPException(
            status_code=404,
            detail="File not found"
        )


# ==========================================================
# Supabase API URL
# ==========================================================

def storage_url(
    name: str,
    authenticated: bool = False
) -> str:

    validate_filename(name)

    base_url = settings.SUPABASE_URL.strip().rstrip("/")
    bucket = settings.SUPABASE_STORAGE_BUCKET

    prefix = (
        "object/authenticated"
        if authenticated
        else "object"
    )

    return f"{base_url}/storage/v1/{prefix}/{bucket}/{name}"


# ==========================================================
# Supabase Authentication
# ==========================================================

def storage_headers() -> dict:

    return {
        "apikey": settings.SUPABASE_SECRET_KEY.strip()
    }


# ==========================================================
# Upload File
# ==========================================================

def save_file(
    name: str,
    content: bytes,
    content_type: str
) -> None:

    validate_filename(name)

    # Local development storage
    if not cloud_configured():

        path = Path(settings.UPLOAD_DIR) / name

        path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        path.write_bytes(content)

        return

    # Supabase cloud storage
    try:

        response = httpx.post(
            storage_url(name),
            content=content,
            headers={
                **storage_headers(),
                "Content-Type": content_type,
                "x-upsert": "false"
            },
            timeout=30
        )

        response.raise_for_status()

    except httpx.HTTPError:

        logger.error("Supabase file upload failed")

        raise HTTPException(
            status_code=503,
            detail="File upload failed. Please try again."
        )


# ==========================================================
# Download File
# ==========================================================

def read_file_content(name: str) -> bytes:

    validate_filename(name)

    if cloud_configured():

        try:

            response = httpx.get(
                storage_url(
                    name,
                    authenticated=True
                ),
                headers=storage_headers(),
                timeout=30
            )

            if response.is_success:
                return response.content

            if response.status_code != 404:
                response.raise_for_status()

        except httpx.HTTPError:

            logger.error(
                "Supabase file download failed"
            )

            raise HTTPException(
                status_code=503,
                detail="File storage is temporarily unavailable"
            )

    # Support previously uploaded local files
    path = Path(settings.UPLOAD_DIR) / name

    if not path.is_file():

        raise HTTPException(
            status_code=404,
            detail="File not found"
        )

    return path.read_bytes()


# ==========================================================
# Delete File
# ==========================================================

def delete_file(name: str) -> None:

    validate_filename(name)

    if cloud_configured():

        try:

            response = httpx.delete(
                storage_url(name),
                headers=storage_headers(),
                timeout=30
            )

            if response.status_code != 404:
                response.raise_for_status()

        except httpx.HTTPError:

            logger.error(
                "Supabase file deletion failed"
            )

            raise HTTPException(
                status_code=503,
                detail="File deletion failed"
            )

    # Remove local copy if present
    path = Path(settings.UPLOAD_DIR) / name

    path.unlink(missing_ok=True)


# ==========================================================
# Database Rollback Cleanup
# ==========================================================

def cleanup_file(name: str) -> None:

    try:

        delete_file(name)

    except Exception:

        logger.error(
            "File cleanup failed after database rollback"
        )


# ==========================================================
# Secure File Response
# ==========================================================

def file_response(
    name: str,
    private: bool = False
) -> Response:

    content = read_file_content(name)

    extension = Path(name).suffix.lower()

    content_type = CONTENT_TYPES.get(
        extension,
        "application/octet-stream"
    )

    return Response(
        content=content,
        media_type=content_type,
        headers={
            "Content-Disposition":
                f'inline; filename="{name}"',

            "X-Content-Type-Options":
                "nosniff",

            "Content-Security-Policy":
                "sandbox",

            "Cache-Control":
                "no-store"
                if private
                else "private, max-age=300"
        }
    )
