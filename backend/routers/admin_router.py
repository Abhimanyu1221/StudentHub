import csv
import io
import secrets
import string
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.auth import get_password_hash, require_super_admin
from backend.database import get_db
from backend.models import (
    AuditEvent, CampusListing, CampusRequest, Notice, Space, User, UserRole, get_utc_now,
)
from backend.routers.upload_router import validate_notice_attachment
from backend.schemas import (
    ManagerCredentialResponse, NoticeResponse, NoticeUpdate, SpaceCreate, SpaceResponse,
    SpaceUpdate, UserCreate, UserResponse, UserUpdate,
)

router = APIRouter(prefix="/api/admin", tags=["Super Admin Portal"])


def generate_temp_password(length: int = 8) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _notice_response(notice: Notice) -> NoticeResponse:
    now = get_utc_now()
    result = NoticeResponse.model_validate(notice)
    result.space_name = notice.space.name
    result.space_type = notice.space.type
    result.is_expired = bool(notice.expires_at and notice.expires_at <= now)
    return result


@router.get("/stats")
def get_admin_stats(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    now = get_utc_now()
    total_notices = db.query(Notice).count()
    expired = db.query(Notice).filter(Notice.expires_at.isnot(None), Notice.expires_at <= now).count()
    listings = db.query(CampusListing).all()
    pending_requests = db.query(CampusRequest).filter(CampusRequest.status == "pending").count()
    return {
        "spaces": {
            "total": db.query(Space).count(),
            "active": db.query(Space).filter(Space.is_active == True).count(),
        },
        "managers": {
            "total": db.query(User).filter(User.role == UserRole.SPACE_MANAGER).count(),
            "active": db.query(User).filter(User.role == UserRole.SPACE_MANAGER, User.is_active == True).count(),
        },
        "students": {
            "total": db.query(User).filter(User.role == UserRole.STUDENT).count(),
            "active": db.query(User).filter(User.role == UserRole.STUDENT, User.is_active == True).count(),
            "unverified": db.query(User).filter(User.role == UserRole.STUDENT, User.email_verified == False).count(),
        },
        "notices": {
            "total": total_notices,
            "expired": expired,
            "draft": db.query(Notice).filter(Notice.is_draft == True).count(),
            "hidden": db.query(Notice).filter(Notice.is_hidden == True).count(),
        },
        "campus": {
            "listings": len(listings),
            "pending": sum(r.moderation == "pending" for r in listings),
            "draft": sum(r.moderation == "draft" for r in listings),
            "expired": sum(bool(r.expires_at and r.expires_at <= now) for r in listings),
            "pending_requests": pending_requests,
        },
    }


# --- Space Management ---

@router.get("/spaces", response_model=list[SpaceResponse])
def get_all_spaces_admin(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    return db.query(Space).order_by(Space.created_at.desc()).all()


@router.post("/spaces", response_model=SpaceResponse, status_code=status.HTTP_201_CREATED)
def create_space_admin(space_in: SpaceCreate, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    new_space = Space(
        name=space_in.name,
        description=space_in.description,
        college=space_in.college,
        type=space_in.type,
        is_active=True,
    )
    db.add(new_space)
    db.add(AuditEvent(actor_id=admin.id, action="admin.space.create", target=space_in.name[:200]))
    db.commit()
    db.refresh(new_space)
    return new_space


@router.put("/spaces/{space_id}", response_model=SpaceResponse)
def update_space_admin(space_id: int, space_in: SpaceUpdate, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    space = db.query(Space).filter(Space.id == space_id).first()
    if not space:
        raise HTTPException(404, "Space not found")
    for field, value in space_in.model_dump(exclude_unset=True).items():
        setattr(space, field, value)
    db.add(AuditEvent(actor_id=admin.id, action="admin.space.update", target=str(space_id)))
    db.commit()
    db.refresh(space)
    return space


# --- Manager Management ---

@router.get("/managers", response_model=list[UserResponse])
def get_all_managers_admin(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    return db.query(User).filter(User.role == UserRole.SPACE_MANAGER).order_by(User.created_at.desc()).all()


@router.post("/managers", response_model=ManagerCredentialResponse, status_code=status.HTTP_201_CREATED)
def create_manager_admin(user_in: UserCreate, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == user_in.username).first():
        raise HTTPException(400, "Username already exists")
    if user_in.email and db.query(User).filter(User.email == user_in.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    temp_password = user_in.password or generate_temp_password(16)
    if not 12 <= len(temp_password.encode()) <= 72:
        raise HTTPException(422, "Password must be 12–72 bytes")
    if user_in.space_id and not db.get(Space, user_in.space_id):
        raise HTTPException(422, "Invalid space")
    new_user = User(
        username=user_in.username,
        password_hash=get_password_hash(temp_password),
        must_change_password=True,
        full_name=user_in.full_name,
        email=user_in.email.lower() if user_in.email else None,
        office_location=user_in.office_location,
        bio=user_in.bio,
        role=UserRole.SPACE_MANAGER,
        space_id=user_in.space_id,
        is_active=True,
        email_verified=True,
    )
    db.add(new_user)
    db.add(AuditEvent(actor_id=admin.id, action="admin.manager.create", target=user_in.username[:200]))
    db.commit()
    db.refresh(new_user)
    return ManagerCredentialResponse(
        user=UserResponse.model_validate(new_user),
        temporary_password=temp_password,
    )


@router.put("/managers/{manager_id}", response_model=UserResponse)
def update_manager_admin(manager_id: int, user_in: UserUpdate, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    manager = db.query(User).filter(User.id == manager_id, User.role == UserRole.SPACE_MANAGER).first()
    if not manager:
        raise HTTPException(404, "Manager not found")
    update_data = user_in.model_dump(exclude_unset=True)
    if update_data.get("space_id") and not db.get(Space, update_data["space_id"]):
        raise HTTPException(422, "Invalid space")
    if update_data.get("email"):
        update_data["email"] = update_data["email"].lower()
    if "is_active" in update_data or "space_id" in update_data:
        manager.session_version += 1
    for field, value in update_data.items():
        setattr(manager, field, value)
    db.add(AuditEvent(actor_id=admin.id, action="admin.manager.update", target=str(manager_id)))
    db.commit()
    db.refresh(manager)
    return manager


@router.post("/managers/{manager_id}/reset-password")
def reset_manager_password(manager_id: int, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    manager = db.query(User).filter(User.id == manager_id, User.role == UserRole.SPACE_MANAGER).first()
    if not manager:
        raise HTTPException(404, "Manager not found")
    password = generate_temp_password(20)
    manager.password_hash = get_password_hash(password)
    manager.must_change_password = True
    manager.session_version += 1
    db.add(AuditEvent(actor_id=admin.id, action="admin.manager.reset_password", target=str(manager_id)))
    db.commit()
    return {"temporary_password": password}


# --- Student accounts ---

@router.get("/students")
def get_students(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    users = db.query(User).filter(User.role == UserRole.STUDENT).order_by(User.id.desc()).limit(1000).all()
    return [{
        "id": u.id, "username": u.username, "full_name": u.full_name, "email": u.email,
        "active": u.is_active, "email_verified": u.email_verified,
        "must_change_password": u.must_change_password, "created_at": u.created_at,
    } for u in users]


@router.put("/students/{student_id}", status_code=200)
def update_student(student_id: int, payload: dict, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    student = db.query(User).filter(User.id == student_id, User.role == UserRole.STUDENT).first()
    if not student:
        raise HTTPException(404, "Student not found")
    if "is_active" in payload:
        student.is_active = bool(payload["is_active"])
        student.session_version += 1
    if "email_verified" in payload:
        student.email_verified = bool(payload["email_verified"])
        if student.email_verified and student.is_active:
            student.session_version += 1
    db.add(AuditEvent(actor_id=admin.id, action="admin.student.update", target=str(student_id)))
    db.commit()
    return {"id": student.id, "is_active": student.is_active, "email_verified": student.email_verified}


# --- Notice override ---

@router.get("/notices", response_model=list[NoticeResponse])
def get_all_notices_admin(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    return [_notice_response(n) for n in db.query(Notice).order_by(Notice.created_at.desc()).all()]


@router.put("/notices/{notice_id}", response_model=NoticeResponse)
def update_notice_admin(notice_id: int, notice_in: NoticeUpdate, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    update_data = notice_in.model_dump(exclude_unset=True)
    if "attachment_url" in update_data:
        validate_notice_attachment(db, update_data["attachment_url"], admin)
    if "expires_at" in update_data and update_data["expires_at"] is not None:
        value = update_data["expires_at"]
        normalized = value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        if normalized <= get_utc_now():
            raise HTTPException(400, "Expiry must be in the future")
        update_data["expires_at"] = normalized
    for field, value in update_data.items():
        setattr(notice, field, value)
    notice.updated_at = get_utc_now()
    db.add(AuditEvent(actor_id=admin.id, action="admin.notice.update", target=str(notice_id)))
    db.commit()
    db.refresh(notice)
    return _notice_response(notice)


@router.delete("/notices/{notice_id}")
def delete_notice_admin(notice_id: int, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(Notice.id == notice_id).first()
    if not notice:
        raise HTTPException(404, "Notice not found")
    notice.is_hidden = True
    db.add(AuditEvent(actor_id=admin.id, action="admin.notice.archive", target=str(notice_id)))
    db.commit()
    return {"message": "Notice archived by Super Admin", "id": notice_id}


# --- Audit and authorized export ---

@router.get("/audit")
def get_audit(admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    return [{
        "id": event.id, "actor_id": event.actor_id, "action": event.action,
        "target": event.target, "detail": event.detail, "date": event.created_at,
    } for event in db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(500)]


def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


@router.get("/export/{entity}")
def export_records(entity: str, admin: User = Depends(require_super_admin), db: Session = Depends(get_db)):
    output = io.StringIO()
    writer = csv.writer(output)
    if entity == "notices":
        writer.writerow(["id", "space_id", "author_id", "title", "category", "is_important", "is_draft", "is_hidden", "expires_at", "created_at"])
        rows = db.query(Notice).order_by(Notice.id).limit(20000)
        for n in rows:
            writer.writerow([_csv_safe(v) for v in (n.id, n.space_id, n.author_id, n.title, n.category.value, n.is_important, n.is_draft, n.is_hidden, n.expires_at, n.created_at)])
    elif entity == "spaces":
        writer.writerow(["id", "name", "type", "college", "is_active", "is_verified", "created_at"])
        for s in db.query(Space).order_by(Space.id).limit(5000):
            writer.writerow([_csv_safe(v) for v in (s.id, s.name, s.type.value, s.college, s.is_active, s.is_verified, s.created_at)])
    elif entity == "managers":
        writer.writerow(["id", "username", "full_name", "email", "space_id", "is_active", "email_verified", "created_at"])
        for u in db.query(User).filter(User.role == UserRole.SPACE_MANAGER).order_by(User.id).limit(5000):
            writer.writerow([_csv_safe(v) for v in (u.id, u.username, u.full_name, u.email, u.space_id, u.is_active, u.email_verified, u.created_at)])
    elif entity == "students":
        writer.writerow(["id", "username", "full_name", "email", "is_active", "email_verified", "created_at"])
        for u in db.query(User).filter(User.role == UserRole.STUDENT).order_by(User.id).limit(20000):
            writer.writerow([_csv_safe(v) for v in (u.id, u.username, u.full_name, u.email, u.is_active, u.email_verified, u.created_at)])
    elif entity == "listings":
        writer.writerow(["id", "kind", "title", "status", "moderation", "space_id", "owner_id", "expires_at", "created_at"])
        for r in db.query(CampusListing).order_by(CampusListing.id).limit(20000):
            writer.writerow([_csv_safe(v) for v in (r.id, r.kind, r.title, r.status, r.moderation, r.space_id, r.owner_id, r.expires_at, r.created_at)])
    elif entity == "requests":
        writer.writerow(["id", "listing_id", "kind", "status", "identity_verified", "created_at", "resolution_note"])
        for r in db.query(CampusRequest).order_by(CampusRequest.id).limit(20000):
            writer.writerow([_csv_safe(v) for v in (r.id, r.listing_id, r.kind, r.status, r.identity_verified, r.created_at, r.resolution_note)])
    elif entity == "audit":
        writer.writerow(["id", "actor_id", "action", "target", "detail", "created_at"])
        for e in db.query(AuditEvent).order_by(AuditEvent.id).limit(20000):
            writer.writerow([_csv_safe(v) for v in (e.id, e.actor_id, e.action, e.target, e.detail, e.created_at)])
    else:
        raise HTTPException(400, "Unsupported export entity")
    db.add(AuditEvent(actor_id=admin.id, action="admin.export", target=entity))
    db.commit()
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="studenthub-{entity}.csv"', "Cache-Control": "no-store"},
    )
