import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from backend import ratelimit
from backend.auth import require_space_manager
from backend.config import settings
from backend.database import get_db
from backend.models import NoticeFile, User
from backend.uploader import validate_upload, safe_original_name
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api", tags=["File Uploads"])

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}


@router.post("/upload")
async def upload_attachment(
    file: UploadFile = File(...),
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):
    ratelimit.check(f"notice-upload:{current_user.id}", settings.UPLOADS_PER_HOUR, 3600)
    file_ext = os.path.splitext(file.filename or "")[1].lower()
    if file_ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file format. Allowed: PDF, JPG, JPEG, PNG.",
        )
    content = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    content, metadata = validate_upload(content, file_ext)

    unique_filename = f"{uuid.uuid4().hex}{file_ext}"
    path = Path(settings.UPLOAD_DIR) / unique_filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    try:
        db.add(NoticeFile(
            name=unique_filename,
            owner_id=current_user.id,
            size=len(content),
            original_name=safe_original_name(file.filename),
            content_type=metadata["content_type"],
        ))
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise

    return {
        "filename": file.filename,
        "attachment_url": f"/static/uploads/{unique_filename}",
        "size_bytes": len(content),
        "content_type": metadata["content_type"],
    }


def validate_notice_attachment(db: Session, attachment_url: str | None, user: User) -> None:
    """Ensure a local notice attachment was uploaded by the signed-in manager."""
    if not attachment_url or not attachment_url.startswith("/static/uploads/"):
        return
    name = attachment_url.rsplit("/", 1)[-1]
    record = db.get(NoticeFile, name)
    if not record:
        raise HTTPException(403, "Attachment was not uploaded through StudentHub")
    if record.owner_id != user.id and user.role.value != "SUPER_ADMIN":
        raise HTTPException(403, "You can only attach files you uploaded")
