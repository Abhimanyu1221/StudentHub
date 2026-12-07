from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.auth import require_space_manager
from backend.database import get_db
from backend.models import AuditEvent, Notice, Space, User, UserRole, get_utc_now
from backend.routers.upload_router import validate_notice_attachment
from backend.schemas import NoticeCreate, NoticeResponse, NoticeUpdate, SpaceResponse

router = APIRouter(prefix="/api/manager", tags=["Manager Portal"])


def _notice_response(notice: Notice, now=None) -> NoticeResponse:
    now = now or get_utc_now()
    result = NoticeResponse.model_validate(notice)
    result.space_name = notice.space.name
    result.space_type = notice.space.type
    result.is_expired = bool(notice.expires_at and notice.expires_at <= now)
    return result


def _validate_expiry(expires_at):
    if expires_at is not None:
        normalized = expires_at.astimezone(timezone.utc).replace(tzinfo=None) if expires_at.tzinfo else expires_at
        if normalized <= get_utc_now():
            raise HTTPException(400, "Expiry must be in the future")
        return normalized
    return expires_at


@router.get("/me")
def get_manager_me(current_user: User = Depends(require_space_manager), db: Session = Depends(get_db)):
    if not current_user.space_id and current_user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(400, "Manager account is not assigned to any Space")

    now = get_utc_now()
    if current_user.role == UserRole.SUPER_ADMIN:
        space = db.query(Space).order_by(Space.id).first()
        all_notices = db.query(Notice).all()
    else:
        space = db.query(Space).filter(Space.id == current_user.space_id).first()
        all_notices = db.query(Notice).filter(Notice.space_id == current_user.space_id).all()

    return {
        "user": {"id": current_user.id, "username": current_user.username, "role": current_user.role},
        "space": SpaceResponse.model_validate(space) if space else None,
        "stats": {
            "total_notices": len(all_notices),
            "active_notices": sum(not n.expires_at or n.expires_at > now for n in all_notices),
            "expired_notices": sum(bool(n.expires_at and n.expires_at <= now) for n in all_notices),
            "draft_notices": sum(bool(n.is_draft) for n in all_notices),
        },
    }


@router.get("/notices", response_model=list[NoticeResponse])
def get_manager_notices(
    draft: bool | None = None,
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):
    if current_user.role == UserRole.SUPER_ADMIN and not current_user.space_id:
        q = db.query(Notice)
    else:
        if not current_user.space_id:
            raise HTTPException(400, "Manager has no assigned space")
        q = db.query(Notice).filter(Notice.space_id == current_user.space_id)
    if draft is not None:
        q = q.filter(Notice.is_draft == draft)
    notices = q.order_by(Notice.created_at.desc()).all()
    now = get_utc_now()
    return [_notice_response(n, now) for n in notices]


@router.get("/notices/{notice_id}", response_model=NoticeResponse)
def get_manager_notice(notice_id: int, current_user: User = Depends(require_space_manager), db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    if current_user.role != UserRole.SUPER_ADMIN and notice.space_id != current_user.space_id:
        raise HTTPException(403, "Forbidden")
    return _notice_response(notice)


@router.post("/notices", response_model=NoticeResponse, status_code=status.HTTP_201_CREATED)
def create_notice(
    notice_in: NoticeCreate,
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):
    if current_user.role == UserRole.SUPER_ADMIN:
        target_space_id = notice_in.space_id or db.query(Space).filter(Space.is_active == True).with_entities(Space.id).scalar()
        if not target_space_id:
            raise HTTPException(400, "No active Space found to attach notice")
    else:
        if not current_user.space_id:
            raise HTTPException(400, "Space Manager has no assigned Space")
        target_space_id = current_user.space_id

    if not db.query(Space).filter(Space.id == target_space_id, Space.is_active == True).first():
        raise HTTPException(400, "Space not found or inactive")

    validate_notice_attachment(db, notice_in.attachment_url, current_user)
    expires_at = _validate_expiry(notice_in.expires_at)

    new_notice = Notice(
        space_id=target_space_id,
        author_id=current_user.id,
        title=notice_in.title,
        description=notice_in.description,
        category=notice_in.category,
        is_important=notice_in.is_important,
        attachment_url=notice_in.attachment_url,
        expires_at=expires_at,
        is_hidden=False,
        is_draft=notice_in.is_draft,
    )
    db.add(new_notice)
    db.add(AuditEvent(actor_id=current_user.id, action="notice.create", target=str(target_space_id), detail="draft" if notice_in.is_draft else "published"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not save notice; please retry")
    db.refresh(new_notice)
    return _notice_response(new_notice)


@router.put("/notices/{notice_id}", response_model=NoticeResponse)
def update_notice(
    notice_id: int,
    notice_in: NoticeUpdate,
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    if current_user.role != UserRole.SUPER_ADMIN and notice.space_id != current_user.space_id:
        raise HTTPException(403, "Forbidden: You cannot modify notices from another Space")

    update_data = notice_in.model_dump(exclude_unset=True)
    if "attachment_url" in update_data:
        validate_notice_attachment(db, update_data["attachment_url"], current_user)
    if "expires_at" in update_data:
        update_data["expires_at"] = _validate_expiry(update_data["expires_at"])
    for field, value in update_data.items():
        setattr(notice, field, value)
    notice.updated_at = get_utc_now()
    db.add(AuditEvent(actor_id=current_user.id, action="notice.update", target=str(notice.id), detail="draft" if notice.is_draft else "published"))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Could not update notice; please retry")
    db.refresh(notice)
    return _notice_response(notice)


@router.patch("/notices/{notice_id}/publish", response_model=NoticeResponse)
def publish_notice(notice_id: int, current_user: User = Depends(require_space_manager), db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    if current_user.role != UserRole.SUPER_ADMIN and notice.space_id != current_user.space_id:
        raise HTTPException(403, "Forbidden")
    if notice.expires_at and notice.expires_at <= get_utc_now():
        raise HTTPException(400, "Notice has expired; update the expiry before publishing")
    notice.is_draft = False
    notice.is_hidden = False
    db.add(AuditEvent(actor_id=current_user.id, action="notice.publish", target=str(notice.id)))
    db.commit()
    db.refresh(notice)
    return _notice_response(notice)


@router.patch("/notices/{notice_id}/draft", response_model=NoticeResponse)
def draft_notice(notice_id: int, current_user: User = Depends(require_space_manager), db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    if current_user.role != UserRole.SUPER_ADMIN and notice.space_id != current_user.space_id:
        raise HTTPException(403, "Forbidden")
    notice.is_draft = True
    db.add(AuditEvent(actor_id=current_user.id, action="notice.draft", target=str(notice.id)))
    db.commit()
    db.refresh(notice)
    return _notice_response(notice)


@router.delete("/notices/{notice_id}", status_code=status.HTTP_200_OK)
def delete_notice(
    notice_id: int,
    current_user: User = Depends(require_space_manager),
    db: Session = Depends(get_db),
):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    if current_user.role != UserRole.SUPER_ADMIN and notice.space_id != current_user.space_id:
        raise HTTPException(403, "Forbidden: You cannot delete notices from another Space")
    notice.is_hidden = True
    db.add(AuditEvent(actor_id=current_user.id, action="notice.archive", target=str(notice.id)))
    db.commit()
    return {"message": "Notice archived successfully", "id": notice_id}
