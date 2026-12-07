
import os
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from backend import ratelimit
from backend.auth import require_space_manager
from backend.config import settings
from backend.database import get_db
from backend.models import NoticeFile, User
from backend.uploader import validate_upload, safe_original_name
from backend.storage import save_file, cleanup_file


router = APIRouter(
    prefix="/api",
    tags=["File Uploads"]
)

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png"
}


# ==========================================================
# Upload Notice Attachment
# ==========================================================

@router.post("/upload")
async def upload_attachment(
    file: UploadFile = File(...),
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):

    # Apply upload rate limit
    ratelimit.check(
        f"notice-upload:{current_user.id}",
        settings.UPLOADS_PER_HOUR,
        3600
    )

    # Validate file extension
    file_ext = os.path.splitext(
        file.filename or ""
    )[1].lower()

    if file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Allowed: PDF, JPG, JPEG, PNG.",
        )

    # Read and validate file content
    content = await file.read(
        settings.MAX_UPLOAD_BYTES + 1
    )

    content, metadata = await run_in_threadpool(
        validate_upload,
        content,
        file_ext
    )

    # Generate a unique filename
    unique_filename = f"{uuid.uuid4().hex}{file_ext}"

    # Store file in Supabase or local development storage
    await run_in_threadpool(
        save_file,
        unique_filename,
        content,
        metadata["content_type"]
    )

    # Save attachment metadata in PostgreSQL
    try:

        db.add(
            NoticeFile(
                name=unique_filename,
                owner_id=current_user.id,
                size=len(content),
                original_name=safe_original_name(
                    file.filename
                ),
                content_type=metadata["content_type"],
            )
        )

        db.commit()

    except Exception:

        # Roll back the failed database transaction
        db.rollback()

        # Attempt to remove the uploaded file
        await run_in_threadpool(
            cleanup_file,
            unique_filename
        )

        raise

    # Return existing attachment URL format
    return {
        "filename": file.filename,
        "attachment_url": f"/static/uploads/{unique_filename}",
        "size_bytes": len(content),
        "content_type": metadata["content_type"],
    }


# ==========================================================
# Validate Notice Attachment Ownership
# ==========================================================

def validate_notice_attachment(
    db: Session,
    attachment_url: str | None,
    user: User
) -> None:

    """Ensure a StudentHub attachment belongs to the authorized manager."""

    if (
        not attachment_url
        or not attachment_url.startswith("/static/uploads/")
    ):
        return

    name = attachment_url.rsplit("/", 1)[-1]

    record = db.get(NoticeFile, name)

    if not record:
        raise HTTPException(
            status_code=403,
            detail="Attachment was not uploaded through StudentHub"
        )

    if (
        record.owner_id != user.id
        and user.role.value != "SUPER_ADMIN"
    ):
        raise HTTPException(
            status_code=403,
            detail="You can only attach files you uploaded"
        )
