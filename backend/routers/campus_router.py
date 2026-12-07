import csv
import io
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, File, UploadFile, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_, cast, String, Float, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.auth import (
    get_current_user, require_space_manager, require_super_admin, get_password_hash,
    verify_password,
)
from backend.emailer import send_email, verification_email, password_reset_email, smtp_configured
from backend.models import (
    User, UserRole, Space, SpaceType, CampusListing, CampusFile, CampusRequest,
    CampusSave, AuditEvent, Notice, NoticeSave, get_utc_now,
)
from backend import ratelimit
from backend.tokens import issue_token
from backend.uploader import validate_upload, safe_original_name, IMAGE_EXTENSIONS, ALLOWED_EXTENSIONS

router = APIRouter(prefix="/api/campus", tags=["Campus services"])

# kind -> (required fields, allowed statuses, allowed space types)
RULES = {
    "lost": (["item_category", "location", "date"], ["Lost", "Found", "Claimed", "Returned"], ["LOST_AND_FOUND"]),
    "housing": (["rent", "deposit", "address", "housing_type", "occupancy", "facilities", "distance"], ["Available", "Occupied"], ["ACCOMMODATION"]),
    "events": (["start", "end", "venue", "deadline", "fee", "organizer"], ["Scheduled", "Cancelled", "Completed"], ["EVENTS"]),
    "jobs": (["company", "qualifications", "skills", "salary", "deadline", "location", "work_mode", "job_type"], ["Open", "Closed"], ["OPPORTUNITIES"]),
    "materials": (["department", "course", "semester", "subject", "material_type"], ["Available", "Archived"], ["ACADEMIC", "DEPARTMENT"]),
    "academic": (["department", "semester", "academic_type", "deadline"], ["Active", "Archived"], ["COLLEGE", "DEPARTMENT", "ACADEMIC"]),
    "market": (["price", "condition", "item_category", "negotiable"], ["Available", "Sold"], ["GENERAL", "STUDENT_COMMUNITY"]),
    "community": (["coordinator", "activities"], ["Active", "Inactive"], ["STUDENT_COMMUNITY", "EVENTS"]),
}

OPTIONAL = {
    "map_url", "registration_url", "join_url", "contact", "important",
    "subject", "venue", "exam_date", "start_time", "end_time",
    "company_details", "employer_verified", "verified", "available_from",
    "next_activity",
}

# Fields that may never be written by students and are manager-verified.
MANAGER_ONLY = {"employer_verified", "verified"}

CHOICES = {
    "housing_type": ["PG", "Hostel", "Flat", "Shared room"],
    "occupancy": ["Boys", "Girls", "Co-ed"],
    "work_mode": ["Remote", "Hybrid", "On-site"],
    "job_type": ["Full-time", "Part-time", "Internship"],
    "condition": ["New", "Used"],
    "negotiable": ["Yes", "No"],
    "material_type": ["Notes", "Question paper", "Reference"],
    "academic_type": ["Exam", "Assignment", "Practical", "General"],
    "important": ["Yes", "No"],
    "verified": ["Yes", "No"],
    "employer_verified": ["Yes", "No"],
}

NUMERIC = {"rent", "deposit", "distance", "fee", "price", "salary"}
DATE_FIELDS = {"date", "deadline", "exam_date", "available_from", "next_activity"}
DATETIME_FIELDS = {"start", "end"}

TRANSITIONS = {
    "lost": {"Lost": {"Found"}, "Found": {"Lost", "Claimed"}, "Claimed": {"Returned", "Found"}, "Returned": set()},
    "housing": {"Available": {"Occupied"}, "Occupied": {"Available"}},
    "events": {"Scheduled": {"Cancelled", "Completed"}, "Cancelled": {"Scheduled"}, "Completed": {"Scheduled"}},
    "jobs": {"Open": {"Closed"}, "Closed": {"Open"}},
    "materials": {"Available": {"Archived"}, "Archived": {"Available"}},
    "academic": {"Active": {"Archived"}, "Archived": {"Active"}},
    "market": {"Available": {"Sold"}, "Sold": {"Available"}},
    "community": {"Active": {"Inactive"}, "Inactive": {"Active"}},
}

STUDENT_STATUSES = {
    "lost": {"Lost", "Found"},
    "housing": {"Available", "Occupied"},
    "materials": {"Available"},
    "market": {"Available", "Sold"},
}

STUDENT_KINDS = set(STUDENT_STATUSES)
STAFF_KINDS = set(RULES)

REQUIRED_FILES = {"lost": "image", "housing": "image", "market": "image", "materials": "document", "community": "image"}

CONTACT_KINDS = {"housing", "market", "jobs", "community"}


def fail(message, code=400):
    raise HTTPException(code, message)


def active_user(user=Depends(get_current_user)):
    if user.must_change_password:
        fail("Change your password first", 403)
    return user


def owns_space(user, space_id):
    return user.role == UserRole.SUPER_ADMIN or (user.role == UserRole.SPACE_MANAGER and user.space_id == space_id)


def public_query(db):
    return (
        db.query(CampusListing)
        .join(Space, Space.id == CampusListing.space_id)
        .filter(
            Space.is_active == True,
            CampusListing.moderation == "approved",
            CampusListing.status.notin_(["Archived", "Inactive"]),
            or_(CampusListing.expires_at == None, CampusListing.expires_at > get_utc_now()),
        )
    )


def get_listing(db, listing_id):
    row = db.get(CampusListing, listing_id)
    if not row:
        fail("Listing not found", 404)
    return row


def serialize(row, private=False):
    details = dict(row.details or {})
    if not private:
        details.pop("contact", None)
    return dict(
        id=row.id,
        space_id=row.space_id,
        kind=row.kind,
        title=row.title,
        description=row.description,
        details=details,
        files=row.files or [],
        status=row.status,
        moderation=row.moderation,
        reason=row.reason if private else "",
        created_at=row.created_at,
        updated_at=row.updated_at,
        expires_at=row.expires_at,
        demo=row.demo,
    )


def safe_search_clause(kind, q):
    """Search title, description and public detail fields, never `contact`."""
    pattern = "%" + q[:100] + "%"
    clauses = [CampusListing.title.ilike(pattern), CampusListing.description.ilike(pattern)]
    kinds = [kind] if kind else list(RULES)
    for k in kinds:
        for field in RULES[k][0]:
            if field == "contact":
                continue
            clauses.append(CampusListing.details[field].as_string().ilike(pattern))
        for field in ("subject", "venue", "company", "company_details"):
            if field in OPTIONAL:
                clauses.append(CampusListing.details[field].as_string().ilike(pattern))
    return or_(*clauses)


def normalize_text(value):
    return str(value).strip() if value is not None else ""


def parse_date(value, field):
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        fail(f"Invalid {field}")


def parse_datetime(value, field):
    try:
        raw = str(value).strip()
        parsed = datetime.fromisoformat(raw)
        # Event times are entered in India local time and stored as naive IST.
        return parsed
    except (TypeError, ValueError):
        fail(f"Invalid {field}")


def _validate_url(value, field):
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        fail("Use a valid HTTPS link for " + field)
    if len(value) > 500:
        fail("Link is too long")


def validate_status_change(user, kind, current, new):
    if new not in RULES[kind][1]:
        fail("Invalid status")
    if current == new:
        return
    if user.role == UserRole.STUDENT:
        allowed = STUDENT_STATUSES.get(kind, set())
        if current not in allowed or new not in allowed:
            fail("This status change requires a manager", 403)
        if kind == "lost" and current in ("Claimed", "Returned"):
            fail("Claimed items can only be changed by a manager", 403)
        return
    if new not in TRANSITIONS[kind].get(current, set()):
        fail(f"Invalid status transition: {current} → {new}")


def validate(data, db, user, old=None, draft=False):
    if data.kind not in RULES:
        fail("Unknown category")
    fields, statuses, types = RULES[data.kind]

    if not data.status:
        data.status = old.status if old is not None else statuses[0]
    if data.status not in statuses:
        fail("Invalid status")

    space = db.get(Space, data.space_id)
    if not space or not space.is_active or space.type.value not in types:
        fail("Invalid space")
    if user.role != UserRole.STUDENT and not owns_space(user, data.space_id):
        fail("Wrong space", 403)
    if user.role == UserRole.STUDENT and data.kind not in STUDENT_KINDS:
        fail("Official notices require a manager", 403)

    if old is not None:
        if data.kind != old.kind or data.space_id != old.space_id:
            fail("Category and space cannot change")
        validate_status_change(user, data.kind, old.status, data.status)
    elif user.role == UserRole.STUDENT and data.status not in STUDENT_STATUSES.get(data.kind, set()):
        # Students cannot create a listing already in a manager-only state.
        fail("This status requires a manager", 403)

    details = {str(k): normalize_text(v) for k, v in (data.details or {}).items()}
    allowed = set(fields) | OPTIONAL
    unknown = set(details) - allowed
    if unknown:
        fail("Unexpected field: " + sorted(unknown)[0])
    for key in MANAGER_ONLY:
        if key in details and user.role == UserRole.STUDENT:
            fail(key.replace("_", " ").title() + " can only be set by a manager", 403)

    if not draft:
        missing = [k for k in fields if not details.get(k)]
        if missing:
            fail("Missing required field: " + missing[0])

    for key, value in details.items():
        if len(value) > 1000:
            fail("Field too long")
        if key in CHOICES and value and value not in CHOICES[key]:
            fail("Invalid " + key)
        if key in NUMERIC and value:
            try:
                number = float(value)
                if not 0 <= number <= 10_000_000:
                    raise ValueError
            except ValueError:
                fail("Invalid " + key)
            if key in ("rent", "price", "salary") and number <= 0:
                fail(key.title() + " must be greater than zero")
        if key in DATE_FIELDS and value:
            parse_date(value, key)
        if key in DATETIME_FIELDS and value:
            parse_datetime(value, key)
        if key.endswith("_url") and value:
            _validate_url(value, key)
    if details.get("semester"):
        try:
            if not 1 <= int(details["semester"]) <= 12:
                raise ValueError
        except ValueError:
            fail("Semester must be between 1 and 12")
    if details.get("contact") and len(details["contact"]) > 120:
        fail("Contact is too long")

    if not draft and data.kind == "events":
        start = parse_datetime(details["start"], "start")
        end = parse_datetime(details["end"], "end")
        deadline = parse_date(details["deadline"], "deadline")
        if end <= start:
            fail("Event end must be after start")
        if deadline > start.date():
            fail("Registration deadline must be on or before the event date")

    if not draft and data.kind in ("jobs", "academic"):
        deadline = parse_date(details["deadline"], "deadline")
        if deadline < date.today() and user.role == UserRole.STUDENT:
            if old is None or old.status in ("Open", "Active"):
                fail("Deadline must be in the future")

    files = list(data.files or [])
    if len(files) != len(set(files)):
        fail("Duplicate files")
    if len(files) > 6:
        fail("At most six attachments are allowed")
    for name in files:
        record = db.get(CampusFile, name)
        if not record or (record.owner_id != user.id and not (old and name in (old.files or []))):
            fail("Invalid file", 403)
        if data.kind in ("lost", "housing", "market", "community") and name.lower().endswith(".pdf"):
            fail("This category accepts images only")
    required = REQUIRED_FILES.get(data.kind)
    if not draft and required:
        if not any(name.lower().endswith(tuple(IMAGE_EXTENSIONS)) if required == "image" else True for name in files):
            fail("At least one photo is required" if required == "image" else "Upload a study document")
    if not draft and data.kind == "materials" and not files:
        fail("Upload a study document")

    now = get_utc_now()
    fields_set = getattr(data, "model_fields_set", set())
    if "expires_at" in fields_set and data.expires_at is not None:
        if data.expires_at.tzinfo:
            data.expires_at = data.expires_at.astimezone(timezone.utc).replace(tzinfo=None)
        if data.expires_at <= now:
            fail("Expiration must be in the future")
    elif old is None and not draft:
        if data.kind in ("housing", "market"):
            data.expires_at = now + timedelta(days=30)
        elif data.kind == "jobs":
            data.expires_at = datetime.combine(parse_date(details["deadline"], "deadline") + timedelta(days=1), datetime.min.time())
        elif data.kind == "academic":
            data.expires_at = datetime.combine(parse_date(details["deadline"], "deadline") + timedelta(days=1), datetime.min.time())
        elif data.kind == "events":
            data.expires_at = parse_datetime(details["end"], "end") + timedelta(days=1)
        elif data.kind == "community":
            data.expires_at = now + timedelta(days=180)
    elif old is not None and "deadline" in details and data.kind in ("jobs", "academic"):
        boundary = datetime.combine(parse_date(details["deadline"], "deadline") + timedelta(days=1), datetime.min.time())
        if data.expires_at is None:
            data.expires_at = boundary

    if data.kind == "jobs" and not details.get("apply_url"):
        fail("An application link is required")
    if data.kind == "community" and not (details.get("join_url") or details.get("contact")):
        fail("Provide a joining link or contact for the community")


# ---------- Account registration and administration ----------

class Registration(BaseModel):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{3,50}$")
    password: str = Field(min_length=12, max_length=72)
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, db: Session = Depends(get_db)):
    ratelimit.check("registration:" + (request.client.host if request.client else "unknown"), settings.LOGIN_ATTEMPTS_PER_MINUTE, 60)
    if len(data.password.encode()) > 72:
        fail("Password exceeds 72 bytes")
    if db.query(User).filter(or_(User.username == data.username, User.email == data.email.lower())).first():
        fail("Account already exists", 409)
    user = User(
        username=data.username,
        password_hash=get_password_hash(data.password),
        full_name=data.full_name,
        email=data.email.lower(),
        role=UserRole.STUDENT,
        is_active=not settings.REQUIRE_EMAIL_VERIFICATION,
        email_verified=not settings.REQUIRE_EMAIL_VERIFICATION,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        fail("Account already exists", 409)

    raw = issue_token(db, user.id, "email_verify", settings.EMAIL_VERIFY_TOKEN_MINUTES)
    db.add(AuditEvent(actor_id=user.id, action="auth.register", target=str(user.id)))
    db.commit()

    subject, body = verification_email(raw)
    delivery = send_email(user.email, subject, body)
    if delivery["status"] == "sent":
        message = "Registration submitted. Check your email to verify the account."
    elif delivery["status"] == "not_configured":
        message = "Registration submitted. Email delivery is not configured; a college administrator must verify and activate this account."
    else:
        message = "Registration submitted, but the verification email could not be sent. A college administrator can activate the account."
    return {
        "message": message,
        "email_status": delivery["status"],
        "email_status_message": delivery["message"],
        "verification_required": settings.REQUIRE_EMAIL_VERIFICATION,
    }


@router.get("/students")
def students(admin=Depends(require_super_admin), db: Session = Depends(get_db)):
    return [{
        "id": u.id,
        "username": u.username,
        "full_name": u.full_name,
        "email": u.email,
        "active": u.is_active,
        "email_verified": u.email_verified,
        "must_change_password": u.must_change_password,
        "created_at": u.created_at,
    } for u in db.query(User).filter(User.role == UserRole.STUDENT).order_by(User.id.desc()).limit(500)]


class Activation(BaseModel):
    active: bool
    verify_email: bool | None = None


@router.patch("/students/{student_id}")
def activate(student_id: int, data: Activation, admin=Depends(require_super_admin), db: Session = Depends(get_db)):
    u = db.get(User, student_id)
    if not u or u.role != UserRole.STUDENT:
        fail("Student not found", 404)
    u.is_active = data.active
    if data.active and (data.verify_email is None or data.verify_email):
        u.email_verified = True
    if data.verify_email is False:
        u.email_verified = False
    u.session_version += 1
    db.add(AuditEvent(actor_id=admin.id, action="student.activation", target=str(student_id), detail="active" if data.active else "suspended"))
    db.commit()
    return {"active": u.is_active, "email_verified": u.email_verified}


@router.post("/students/{student_id}/reset-password")
def reset_student(student_id: int, admin=Depends(require_super_admin), db: Session = Depends(get_db)):
    u = db.get(User, student_id)
    if not u or u.role != UserRole.STUDENT:
        fail("Student not found", 404)
    password = secrets.token_urlsafe(24)
    u.password_hash = get_password_hash(password)
    u.must_change_password = True
    u.session_version += 1
    db.add(AuditEvent(actor_id=admin.id, action="student.password_reset", target=str(student_id)))
    db.commit()
    return {"temporary_password": password}


# ---------- Spaces and files ----------

@router.get("/spaces/{kind}")
def spaces(kind: str, db: Session = Depends(get_db)):
    if kind not in RULES:
        fail("Unknown category", 404)
    return [{
        "id": s.id, "name": s.name, "is_verified": s.is_verified,
        "cover_image": s.cover_image, "coordinator": s.coordinator,
    } for s in db.query(Space).filter(Space.is_active == True, Space.type.in_(RULES[kind][2])).all()]


@router.post("/files")
async def upload(file: UploadFile = File(...), user=Depends(active_user), db: Session = Depends(get_db)):
    ratelimit.check(f"upload:{user.id}", settings.UPLOADS_PER_HOUR, 3600)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        fail("Unsupported file format. Allowed: PDF, JPG, JPEG, PNG.")
    content = await file.read(settings.MAX_UPLOAD_BYTES + 1)
    content, metadata = validate_upload(content, ext)
    if db.query(CampusFile).filter_by(owner_id=user.id).count() >= settings.UPLOAD_QUOTA_PER_USER:
        fail("Upload quota reached", 429)
    name = uuid.uuid4().hex + ext
    path = Path(settings.UPLOAD_DIR) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    try:
        db.add(CampusFile(
            name=name, owner_id=user.id, size=len(content),
            original_name=safe_original_name(file.filename),
            content_type=metadata["content_type"], sha256=metadata["sha256"],
        ))
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return {"name": name, "size": len(content), "content_type": metadata["content_type"]}


def _public_file_allowed(db, name):
    if not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|jpeg|pdf)", name or ""):
        return False
    return any(
        name in (row.files or [])
        for row in public_query(db).filter(cast(CampusListing.files, String).contains(name)).all()
    )


@router.get("/files/{name}")
def read_file(name: str, db: Session = Depends(get_db)):
    record = db.get(CampusFile, name)
    if not record or not _public_file_allowed(db, name):
        fail("Not found", 404)
    path = Path(settings.UPLOAD_DIR) / name
    if not path.is_file():
        fail("Not found", 404)
    return FileResponse(
        path, filename=name, content_disposition_type="inline",
        headers={"Cache-Control": "private, max-age=300", "Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/private-files/{name}")
def private_file(name: str, user=Depends(active_user), db: Session = Depends(get_db)):
    record = db.get(CampusFile, name)
    if not record or not re.fullmatch(r"[a-f0-9]{32}\.(png|jpg|jpeg|pdf)", name or ""):
        fail("Not found", 404)
    rows = db.query(CampusListing).filter(cast(CampusListing.files, String).contains(name)).all()
    if record.owner_id != user.id and not any(name in (row.files or []) and owns_space(user, row.space_id) for row in rows):
        fail("Forbidden", 403)
    path = Path(settings.UPLOAD_DIR) / name
    if not path.is_file():
        fail("Not found", 404)
    return FileResponse(
        path, filename=name, content_disposition_type="inline",
        headers={"Cache-Control": "no-store", "Content-Security-Policy": "sandbox", "X-Content-Type-Options": "nosniff"},
    )


# ---------- Listings ----------

class ListingIn(BaseModel):
    kind: str
    space_id: int
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=5000)
    details: dict[str, str] = Field(default_factory=dict)
    files: list[str] = Field(default_factory=list, max_length=6)
    status: str = ""
    expires_at: datetime | None = None
    draft: bool = False


@router.get("/listings")
def listings(
    kind: str | None = None, q: str = "", space_id: int | None = None,
    page: int = Query(1, ge=1), sort: str = "newest", status: str = "",
    max_price: float | None = None, field: str = "", value: str = "",
    date_from: str = "", date_to: str = "",
    db: Session = Depends(get_db),
):
    query = public_query(db)
    if kind:
        if kind not in RULES:
            fail("Unknown category", 404)
        query = query.filter(CampusListing.kind == kind)
    if space_id:
        query = query.filter(CampusListing.space_id == space_id)
    if q:
        query = query.filter(safe_search_clause(kind, q.strip()))
    if status in ("Upcoming", "Ongoing", "Completed") and kind == "events":
        now = (get_utc_now() + timedelta(hours=5, minutes=30)).isoformat(timespec="minutes")
        query = query.filter(CampusListing.status == "Scheduled")
        if status == "Upcoming":
            query = query.filter(CampusListing.details["start"].as_string() > now)
        elif status == "Completed":
            query = query.filter(CampusListing.details["end"].as_string() < now)
        else:
            query = query.filter(CampusListing.details["start"].as_string() <= now, CampusListing.details["end"].as_string() >= now)
    elif status:
        query = query.filter(CampusListing.status == status)
    if field and value:
        if field not in {k for rule in RULES.values() for k in rule[0]} or field == "contact":
            fail("Invalid filter")
        query = query.filter(CampusListing.details[field].as_string() == value[:100])
    for raw, op in ((date_from, "from"), (date_to, "to")):
        if raw:
            try:
                dt = datetime.fromisoformat(raw).replace(tzinfo=None)
            except ValueError:
                fail("Invalid date")
            if op == "from":
                query = query.filter(CampusListing.created_at >= dt)
            else:
                query = query.filter(CampusListing.created_at < dt + timedelta(days=1))
    if max_price is not None:
        if kind not in ("housing", "market"):
            fail("Price filter requires housing or market")
        key = "rent" if kind == "housing" else "price"
        query = query.filter(cast(CampusListing.details[key].as_string(), Float) <= max_price)
    total = query.count()
    rows = (
        query.order_by(
            (CampusListing.details["important"].as_string() == "Yes").desc().nullslast(),
            CampusListing.created_at.asc() if sort == "oldest" else CampusListing.created_at.desc(),
            CampusListing.id.desc(),
        )
        .offset((page - 1) * 20)
        .limit(20)
        .all()
    )
    return {"items": [serialize(r) for r in rows], "total": total, "page": page}


@router.get("/listings/{listing_id}")
def detail(listing_id: int, db: Session = Depends(get_db)):
    row = public_query(db).filter(CampusListing.id == listing_id).first()
    if not row:
        fail("Listing not found", 404)
    result = serialize(row)
    records = db.query(CampusFile).filter(CampusFile.name.in_(row.files or [])).all()
    result["file_sizes"] = {f.name: f.size for f in records}
    result["file_metadata"] = {
        f.name: {"size": f.size, "content_type": f.content_type, "sha256": f.sha256}
        for f in records
    }
    return result


@router.post("/listings", status_code=201)
def create(data: ListingIn, user=Depends(active_user), db: Session = Depends(get_db)):
    ratelimit.check(f"submission:{user.id}", settings.SUBMISSIONS_PER_HOUR, 3600)
    validate(data, db, user, draft=data.draft)
    if user.role == UserRole.STUDENT and db.query(CampusListing).filter_by(owner_id=user.id, moderation="pending").count() >= 10:
        fail("Too many pending submissions", 429)
    moderation = "draft" if data.draft else ("pending" if user.role == UserRole.STUDENT else "approved")
    row = CampusListing(
        kind=data.kind, space_id=data.space_id, title=data.title, description=data.description,
        details=data.details, files=data.files, status=data.status,
        expires_at=data.expires_at, owner_id=user.id, moderation=moderation, reason="",
    )
    db.add(row)
    try:
        db.add(AuditEvent(actor_id=user.id, action="campus.create", target="new listing", detail=data.kind))
        db.commit()
    except IntegrityError:
        db.rollback()
        fail("Could not save listing; please retry", 409)
    db.refresh(row)
    return serialize(row, True)


@router.get("/mine")
def mine(user=Depends(active_user), fields: str = "", db: Session = Depends(get_db)):
    q = db.query(CampusListing).filter_by(owner_id=user.id)
    if fields:
        q = q.filter(CampusListing.moderation == fields)
    return [serialize(r, True) for r in q.order_by(CampusListing.id.desc()).limit(500)]


@router.put("/listings/{listing_id}")
def edit(listing_id: int, data: ListingIn, user=Depends(active_user), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if not (row.owner_id == user.id or owns_space(user, row.space_id)):
        fail("Forbidden", 403)
    if user.role == UserRole.STUDENT and row.owner_id != user.id:
        fail("Forbidden", 403)
    validate(data, db, user, old=row, draft=data.draft)
    update = data.model_dump(exclude_unset=True)
    for key, value in update.items():
        if key == "draft":
            continue
        setattr(row, key, value)
    if data.kind in ("jobs", "academic") and "deadline" in (update.get("details") or {}) and data.expires_at:
        row.expires_at = data.expires_at
    if data.draft:
        row.moderation = "draft"
        row.reason = ""
    elif user.role == UserRole.STUDENT:
        row.moderation = "pending"
        row.reason = ""
    else:
        row.moderation = "approved" if row.moderation not in ("archived",) else "approved"
        row.reason = ""
    db.add(AuditEvent(actor_id=user.id, action="campus.edit", target=str(listing_id), detail=data.kind))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        fail("Could not save listing; please retry", 409)
    db.refresh(row)
    return serialize(row, True)


def _listing_payload(row, draft=False):
    return ListingIn(
        kind=row.kind, space_id=row.space_id, title=row.title,
        description=row.description, details=dict(row.details or {}),
        files=list(row.files or []), status=row.status, expires_at=row.expires_at,
        draft=draft,
    )


@router.patch("/listings/{listing_id}/draft")
def save_draft(listing_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if row.owner_id != user.id and not owns_space(user, row.space_id):
        fail("Forbidden", 403)
    row.moderation = "draft"
    row.reason = ""
    db.add(AuditEvent(actor_id=user.id, action="campus.draft", target=str(listing_id)))
    db.commit()
    return serialize(row, True)


@router.patch("/listings/{listing_id}/publish")
def publish(listing_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if row.owner_id != user.id and not owns_space(user, row.space_id):
        fail("Forbidden", 403)
    if row.expires_at and row.expires_at <= get_utc_now():
        fail("Listing has expired; renew it before publishing")
    payload = _listing_payload(row, draft=False)
    validate(payload, db, user, old=row, draft=False)
    row.moderation = "pending" if user.role == UserRole.STUDENT else "approved"
    row.reason = ""
    row.status = payload.status
    row.expires_at = payload.expires_at
    db.add(AuditEvent(actor_id=user.id, action="campus.publish", target=str(listing_id)))
    db.commit()
    return serialize(row, True)


class RenewIn(BaseModel):
    expires_at: datetime
    deadline: str | None = None

    @field_validator("expires_at")
    @classmethod
    def future(cls, value):
        normalized = value.astimezone(timezone.utc).replace(tzinfo=None) if value.tzinfo else value
        if normalized <= get_utc_now():
            raise ValueError("New expiry must be in the future")
        return normalized


@router.patch("/listings/{listing_id}/renew")
def renew(listing_id: int, data: RenewIn, user=Depends(active_user), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if row.owner_id != user.id and not owns_space(user, row.space_id):
        fail("Forbidden", 403)
    row.expires_at = data.expires_at
    if data.deadline:
        if parse_date(data.deadline, "deadline") < date.today():
            fail("New deadline must be in the future")
        row.details = {**(row.details or {}), "deadline": data.deadline}
    if user.role == UserRole.STUDENT:
        row.moderation = "pending"
    else:
        row.moderation = "approved"
    row.reason = ""
    db.add(AuditEvent(actor_id=user.id, action="campus.renew", target=str(listing_id)))
    db.commit()
    return serialize(row, True)


class StatusIn(BaseModel):
    status: str


@router.patch("/listings/{listing_id}/status")
def set_status(listing_id: int, data: StatusIn, user=Depends(active_user), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if row.owner_id != user.id and not owns_space(user, row.space_id):
        fail("Forbidden", 403)
    validate_status_change(user, row.kind, row.status, data.status)
    row.status = data.status
    if user.role == UserRole.STUDENT:
        row.moderation = "pending"
    db.add(AuditEvent(actor_id=user.id, action="campus.status", target=str(listing_id), detail=data.status))
    db.commit()
    return serialize(row, True)


@router.get("/review")
def review(
    user=Depends(require_space_manager), moderation: str = "", kind: str = "",
    space_id: int | None = None, q: str = "", expired: bool = False,
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
):
    qry = db.query(CampusListing)
    if user.role != UserRole.SUPER_ADMIN:
        qry = qry.filter_by(space_id=user.space_id)
    if space_id and user.role == UserRole.SUPER_ADMIN:
        qry = qry.filter_by(space_id=space_id)
    if moderation:
        qry = qry.filter(CampusListing.moderation == moderation)
    if kind:
        qry = qry.filter(CampusListing.kind == kind)
    if expired:
        qry = qry.filter(CampusListing.expires_at.isnot(None), CampusListing.expires_at <= get_utc_now())
    if q:
        qry = qry.filter(safe_search_clause(kind or None, q.strip()))
    rows = qry.order_by(CampusListing.id.desc()).offset((page - 1) * 100).limit(100).all()
    return [serialize(r, True) for r in rows]


@router.get("/stats")
def stats(user=Depends(require_space_manager), db: Session = Depends(get_db)):
    base = db.query(CampusListing)
    if user.role != UserRole.SUPER_ADMIN:
        base = base.filter_by(space_id=user.space_id)
    rows = base.all()
    now = get_utc_now()
    request_q = (
        db.query(CampusRequest, CampusListing)
        .join(CampusListing, CampusRequest.listing_id == CampusListing.id)
    )
    if user.role != UserRole.SUPER_ADMIN:
        request_q = request_q.filter(CampusListing.space_id == user.space_id)
    requests = request_q.all()
    return {
        "listings": {
            "total": len(rows),
            "approved": sum(r.moderation == "approved" for r in rows),
            "pending": sum(r.moderation == "pending" for r in rows),
            "draft": sum(r.moderation == "draft" for r in rows),
            "rejected": sum(r.moderation == "rejected" for r in rows),
            "archived": sum(r.moderation == "archived" for r in rows),
            "expired": sum(bool(r.expires_at and r.expires_at <= now) for r in rows),
        },
        "requests": {
            "pending": sum(r.status == "pending" for r, _ in requests),
            "approved": sum(r.status == "approved" for r, _ in requests),
            "claims_pending": sum(r.status == "pending" and r.kind == "claim" for r, _ in requests),
            "reports_pending": sum(r.status == "pending" and r.kind == "report" for r, _ in requests),
            "contacts_pending": sum(r.status == "pending" and r.kind == "contact" for r, _ in requests),
        },
    }


class Review(BaseModel):
    decision: str
    reason: str = Field(default="", max_length=1000)


@router.patch("/review/{listing_id}")
def moderate(listing_id: int, data: Review, user=Depends(require_space_manager), db: Session = Depends(get_db)):
    row = get_listing(db, listing_id)
    if not owns_space(user, row.space_id):
        fail("Wrong space", 403)
    if data.decision not in ("approved", "rejected", "archived", "draft"):
        fail("Invalid decision")
    if data.decision == "rejected" and not data.reason.strip():
        fail("A rejection reason is required")
    row.moderation = data.decision
    row.reason = data.reason.strip()
    db.add(AuditEvent(actor_id=user.id, action="campus." + data.decision, target=str(listing_id), detail=data.reason[:200]))
    db.commit()
    return serialize(row, True)


# ---------- Claims, reports and contact requests ----------

class RequestIn(BaseModel):
    kind: str
    message: str = Field(min_length=5, max_length=1000)
    claimant_name: str = Field(default="", max_length=120)
    claimant_roll_no: str = Field(default="", max_length=60)
    claimant_email: str = Field(default="", max_length=254)
    proof: str = Field(default="", max_length=1000)

    @field_validator("claimant_email")
    @classmethod
    def email_shape(cls, value):
        if value and not re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", value):
            raise ValueError("Invalid email")
        return value


@router.post("/listings/{listing_id}/requests")
def submit_request(listing_id: int, data: RequestIn, user=Depends(active_user), db: Session = Depends(get_db)):
    ratelimit.check(f"request:{user.id}", settings.SUBMISSIONS_PER_HOUR, 3600)
    row = public_query(db).filter(CampusListing.id == listing_id).first()
    if not row:
        fail("Listing not found", 404)
    if db.query(CampusRequest).filter_by(user_id=user.id, status="pending").count() >= 20:
        fail("Too many pending requests", 429)
    if data.kind not in ("claim", "report", "contact"):
        fail("Invalid request")
    if data.kind == "claim":
        if row.kind != "lost" or row.status != "Found":
            fail("Claims are only accepted for found items")
        if not (data.claimant_name.strip() and data.claimant_roll_no.strip() and data.claimant_email.strip() and data.proof.strip()):
            fail("Name, college ID, email and ownership proof are required for a claim")
    elif data.kind == "report":
        if row.owner_id == user.id:
            fail("You cannot report your own listing")
    elif data.kind == "contact":
        if row.kind not in CONTACT_KINDS:
            fail("This listing does not accept contact requests")
        if not (row.details or {}).get("contact"):
            fail("The owner has not provided a private contact for this listing")
        if row.owner_id == user.id:
            fail("Cannot request contact for your own listing")
    if row.owner_id == user.id and data.kind != "report":
        fail("Cannot request your own listing")
    if db.query(CampusRequest).filter_by(listing_id=listing_id, user_id=user.id, kind=data.kind, status="pending").first():
        fail("Request already pending", 409)
    request_row = CampusRequest(
        listing_id=listing_id, user_id=user.id, kind=data.kind, message=data.message.strip(),
        claimant_name=data.claimant_name.strip() or None,
        claimant_roll_no=data.claimant_roll_no.strip() or None,
        claimant_email=data.claimant_email.strip().lower() or None,
        proof=data.proof.strip() or None,
    )
    db.add(request_row)
    db.add(AuditEvent(actor_id=user.id, action="campus.request", target=str(listing_id), detail=data.kind))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        fail("Request already pending", 409)
    return {"message": "Submitted to manager", "id": request_row.id}


def _request_visible_claimant(request_row, user, listing):
    return user.id == request_row.user_id or owns_space(user, listing.space_id)


@router.get("/requests")
def requests(user=Depends(active_user), status: str = "", kind: str = "", db: Session = Depends(get_db)):
    q = db.query(CampusRequest, CampusListing).join(CampusListing, CampusRequest.listing_id == CampusListing.id)
    if user.role == UserRole.STUDENT:
        q = q.filter(CampusRequest.user_id == user.id)
    elif user.role == UserRole.SPACE_MANAGER:
        q = q.filter(CampusListing.space_id == user.space_id)
    if status:
        q = q.filter(CampusRequest.status == status)
    if kind:
        q = q.filter(CampusRequest.kind == kind)
    result = []
    for request_row, listing in q.order_by(CampusRequest.id.desc()).limit(500):
        full = _request_visible_claimant(request_row, user, listing)
        approved_contact = (
            listing.details or {}
        ).get("contact") if request_row.kind == "contact" and request_row.status == "approved" and (full or owns_space(user, listing.space_id)) else None
        result.append({
            "id": request_row.id,
            "listing_id": request_row.listing_id,
            "title": listing.title,
            "kind": request_row.kind,
            "message": request_row.message,
            "status": request_row.status,
            "identity_verified": request_row.identity_verified,
            "resolution_note": request_row.resolution_note if full else None,
            "claimant_name": request_row.claimant_name if full else None,
            "claimant_roll_no": request_row.claimant_roll_no if full else None,
            "claimant_email": request_row.claimant_email if full else None,
            "proof": request_row.proof if full else None,
            "contact": approved_contact,
            "created_at": request_row.created_at,
        })
    return result


class Resolve(BaseModel):
    decision: str
    identity_verified: bool = False
    resolution_note: str = Field(default="", max_length=1000)


@router.patch("/requests/{request_id}")
def resolve(request_id: int, data: Resolve, user=Depends(require_space_manager), db: Session = Depends(get_db)):
    request_row = db.query(CampusRequest).filter_by(id=request_id).with_for_update().first()
    if not request_row:
        fail("Not found", 404)
    listing = db.query(CampusListing).filter_by(id=request_row.listing_id).with_for_update().first()
    if not listing:
        fail("Listing not found", 404)
    if not owns_space(user, listing.space_id):
        fail("Forbidden", 403)
    if request_row.status != "pending" or data.decision not in ("approved", "rejected"):
        fail("Invalid or already reviewed decision", 409)
    if data.decision == "approved" and request_row.kind == "claim":
        if not data.identity_verified:
            fail("Verify the claimant's identity before approving the claim")
        if listing.status != "Found":
            fail("Item is no longer available to claim", 409)
        listing.status = "Claimed"
        listing.reason = "Claim approved after identity verification"
        db.query(CampusRequest).filter(
            CampusRequest.listing_id == listing.id,
            CampusRequest.id != request_row.id,
            CampusRequest.kind == "claim",
            CampusRequest.status == "pending",
        ).update({"status": "rejected", "resolution_note": "Another verified claim was approved"}, synchronize_session=False)
    if data.decision == "approved" and request_row.kind == "contact" and not (listing.details or {}).get("contact"):
        fail("No private contact is available for this listing")
    if data.decision == "approved" and request_row.kind == "report":
        listing.moderation = "pending"
        listing.reason = "Reported as suspicious; awaiting manager review"
    request_row.status = data.decision
    request_row.identity_verified = bool(data.identity_verified) if request_row.kind == "claim" else False
    request_row.resolution_note = data.resolution_note.strip() or None
    request_row.reviewed_by = user.id
    request_row.reviewed_at = get_utc_now()
    db.add(AuditEvent(actor_id=user.id, action="campus.request." + data.decision, target=str(request_id), detail=request_row.kind))
    db.commit()
    return {"status": request_row.status, "identity_verified": request_row.identity_verified}


# ---------- Saved listings and profile ----------

@router.get("/saved")
def saved(user=Depends(active_user), db: Session = Depends(get_db)):
    return [
        serialize(r)
        for r in public_query(db).join(CampusSave, CampusSave.listing_id == CampusListing.id).filter(CampusSave.user_id == user.id).all()
    ]


@router.put("/saved/{listing_id}")
def save(listing_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    if not public_query(db).filter(CampusListing.id == listing_id).first():
        fail("Not found", 404)
    if not db.get(CampusSave, (user.id, listing_id)):
        db.add(CampusSave(user_id=user.id, listing_id=listing_id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"saved": True}


@router.delete("/saved/{listing_id}")
def unsave(listing_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    row = db.get(CampusSave, (user.id, listing_id))
    if row:
        db.delete(row)
        db.commit()
    return {"saved": False}


@router.get("/profile")
def profile(user=Depends(active_user)):
    return {
        "username": user.username,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "space_id": user.space_id,
        "email_verified": user.email_verified,
    }


class Profile(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(default="", max_length=254)

    @field_validator("email")
    @classmethod
    def email_shape(cls, value):
        if value and not re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", value):
            raise ValueError("Invalid email")
        return value


@router.patch("/profile")
def update_profile(data: Profile, user=Depends(active_user), db: Session = Depends(get_db)):
    user.full_name = data.full_name.strip()
    email_status = None
    if data.email and data.email.lower() != (user.email or "").lower():
        if db.query(User).filter(User.email == data.email.lower(), User.id != user.id).first():
            fail("Email is already registered", 409)
        user.email = data.email.lower()
        if user.role == UserRole.STUDENT:
            user.email_verified = False
            user.session_version += 1
            raw = issue_token(db, user.id, "email_verify", settings.EMAIL_VERIFY_TOKEN_MINUTES)
            subject, body = verification_email(raw)
            email_status = send_email(user.email, subject, body)["status"]
    db.add(AuditEvent(actor_id=user.id, action="profile.update", target=str(user.id)))
    db.commit()
    result = profile(user)
    if email_status:
        result["email_status"] = email_status
    return result


@router.get("/audit")
def audit(user=Depends(require_space_manager), db: Session = Depends(get_db)):
    q = db.query(AuditEvent)
    if user.role != UserRole.SUPER_ADMIN:
        q = q.filter_by(actor_id=user.id)
    return [{
        "action": r.action, "target": r.target, "detail": r.detail, "date": r.created_at,
    } for r in q.order_by(AuditEvent.id.desc()).limit(200)]


# ---------- Exports and demo maintenance ----------

def _csv_safe(value):
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


@router.get("/export")
def export(entity: str = "listings", user=Depends(require_space_manager), db: Session = Depends(get_db)):
    if entity not in ("listings", "requests"):
        fail("Unsupported export", 400)
    output = io.StringIO()
    writer = csv.writer(output)
    if entity == "listings":
        writer.writerow(["id", "kind", "title", "status", "moderation", "space_id", "owner_id", "expires_at", "created_at"])
        q = db.query(CampusListing)
        if user.role != UserRole.SUPER_ADMIN:
            q = q.filter_by(space_id=user.space_id)
        for row in q.order_by(CampusListing.id).limit(10000):
            writer.writerow([_csv_safe(v) for v in (row.id, row.kind, row.title, row.status, row.moderation, row.space_id, row.owner_id, row.expires_at, row.created_at)])
    else:
        writer.writerow(["id", "listing_id", "kind", "status", "identity_verified", "created_at", "resolution_note"])
        q = db.query(CampusRequest, CampusListing).join(CampusListing, CampusRequest.listing_id == CampusListing.id)
        if user.role != UserRole.SUPER_ADMIN:
            q = q.filter(CampusListing.space_id == user.space_id)
        for r, _ in q.order_by(CampusRequest.id).limit(10000):
            writer.writerow([_csv_safe(v) for v in (r.id, r.listing_id, r.kind, r.status, r.identity_verified, r.created_at, r.resolution_note)])
    db.add(AuditEvent(actor_id=user.id, action="export." + entity, target="authorized export"))
    db.commit()
    return Response(
        content=output.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="studenthub-{entity}.csv"', "Cache-Control": "no-store"},
    )


@router.post("/demo/refresh")
def refresh_demo(admin=Depends(require_super_admin), db: Session = Depends(get_db)):
    from backend.campus_seed import refresh_demo_listings
    count = refresh_demo_listings()
    db.add(AuditEvent(actor_id=admin.id, action="demo.refresh", target=str(count)))
    db.commit()
    return {"refreshed": count}


# ---------- Official notice bookmarks ----------

@router.get("/notice-saves")
def notice_saves(user=Depends(active_user), db: Session = Depends(get_db)):
    now = get_utc_now()
    return [
        notice_id for (notice_id,) in (
            db.query(NoticeSave.notice_id)
            .join(Notice)
            .join(Space)
            .filter(
                NoticeSave.user_id == user.id,
                Notice.is_hidden == False,
                Notice.is_draft == False,
                Space.is_active == True,
                or_(Notice.expires_at == None, Notice.expires_at > now),
            )
            .all()
        )
    ]


@router.put("/notice-saves/{notice_id}")
def add_notice_save(notice_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    now = get_utc_now()
    if not db.query(Notice).join(Space).filter(
        Notice.id == notice_id, Notice.is_hidden == False, Notice.is_draft == False,
        Space.is_active == True, or_(Notice.expires_at == None, Notice.expires_at > now),
    ).first():
        fail("Notice not found", 404)
    if not db.get(NoticeSave, (user.id, notice_id)):
        db.add(NoticeSave(user_id=user.id, notice_id=notice_id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"saved": True}


@router.delete("/notice-saves/{notice_id}")
def remove_notice_save(notice_id: int, user=Depends(active_user), db: Session = Depends(get_db)):
    row = db.get(NoticeSave, (user.id, notice_id))
    if row:
        db.delete(row)
        db.commit()
    return {"saved": False}
