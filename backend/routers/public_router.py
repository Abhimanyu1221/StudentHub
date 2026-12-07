from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from backend.database import get_db
from backend.models import CampusListing, Notice, NoticeCategory, Space, SpaceType, User, get_utc_now
from backend.schemas import ManagerDirectoryItem, NoticeResponse, SpaceResponse

router = APIRouter(prefix="/api", tags=["Public Board"])


@router.get("/spaces", response_model=list[SpaceResponse])
def get_spaces(type: SpaceType | None = None, db: Session = Depends(get_db)):
    query = db.query(Space).options(selectinload(Space.managers)).filter(Space.is_active == True)
    if type:
        query = query.filter(Space.type == type)
    spaces = query.order_by(Space.name.asc()).all()

    result = []
    for s in spaces:
        res = SpaceResponse.model_validate(s)
        mgr = next((u for u in s.managers if u.is_active), None)
        if mgr:
            res.manager_name = mgr.full_name or f"{s.name} Representative"
            res.manager_username = None
            res.manager_email = mgr.email or ""
            res.manager_office = mgr.office_location or "Department Office"
            res.manager_bio = mgr.bio
        result.append(res)
    return result


@router.get("/spaces/{space_id}", response_model=SpaceResponse)
def get_space_by_id(space_id: int, db: Session = Depends(get_db)):
    space = db.query(Space).filter(Space.id == space_id, Space.is_active == True).first()
    if not space:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Space not found or inactive")

    res = SpaceResponse.model_validate(space)
    mgr = db.query(User).filter(User.space_id == space.id, User.is_active == True).first()
    if mgr:
        res.manager_name = mgr.full_name or f"{space.name} Representative"
        res.manager_username = None
        res.manager_email = mgr.email or ""
        res.manager_office = mgr.office_location or "Department Office"
        res.manager_bio = mgr.bio
    else:
        res.manager_name = f"{space.name} Coordinator"
        res.manager_username = None
        res.manager_email = None
        res.manager_office = "Central Campus Office"
        res.manager_bio = f"General administration desk for {space.name}."
    return res


@router.get("/managers/directory", response_model=list[ManagerDirectoryItem])
def get_managers_directory(db: Session = Depends(get_db)):
    spaces = db.query(Space).options(selectinload(Space.managers)).filter(Space.is_active == True).order_by(Space.name.asc()).all()
    directory = []
    counts = dict(
        db.query(Notice.space_id, func.count(Notice.id))
        .filter(Notice.is_hidden == False, Notice.is_draft == False)
        .group_by(Notice.space_id)
        .all()
    )

    for s in spaces:
        mgr = next((u for u in s.managers if u.is_active), None)
        notices_count = counts.get(s.id, 0)
        if mgr:
            mgr_name = mgr.full_name or f"{s.name} Representative"
            email = mgr.email or ""
            office = mgr.office_location or f"{s.name} Office"
            bio = mgr.bio or f"Official representative responsible for verified {s.name} announcements, updates, and notice board management."
        else:
            mgr_name = f"{s.name} Coordinator"
            email = ""
            office = "Central Campus Administration"
            bio = f"General campus office overseeing {s.name}. Contact to request an official notice posting."

        directory.append(ManagerDirectoryItem(
            space_id=s.id,
            space_name=s.name,
            space_type=s.type,
            space_description=s.description,
            college=s.college,
            manager_name=mgr_name,
            manager_username="",
            email=email,
            office_location=office,
            bio=bio,
            notices_count=notices_count,
            is_verified=s.is_verified,
        ))
    return directory


@router.get("/spaces/{space_id}/notices", response_model=list[NoticeResponse])
def get_space_notices(
    space_id: int,
    category: NoticeCategory | None = None,
    include_expired: bool = False,
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    space = db.query(Space).filter(Space.id == space_id, Space.is_active == True).first()
    if not space:
        raise HTTPException(404, "Space not found or inactive")

    now = get_utc_now()
    query = db.query(Notice).filter(Notice.space_id == space_id, Notice.is_hidden == False, Notice.is_draft == False)
    if not include_expired:
        query = query.filter(or_(Notice.expires_at == None, Notice.expires_at > now))
    if category:
        query = query.filter(Notice.category == category)

    notices = query.order_by(Notice.is_important.desc(), Notice.created_at.desc(), Notice.id.desc()).offset((page - 1) * limit).limit(limit).all()
    result = []
    for n in notices:
        n_dict = NoticeResponse.model_validate(n)
        n_dict.space_name = space.name
        n_dict.space_type = space.type
        n_dict.is_expired = bool(n.expires_at and n.expires_at <= now)
        result.append(n_dict)
    return result


def _notice_response(notice: Notice) -> NoticeResponse:
    now = get_utc_now()
    result = NoticeResponse.model_validate(notice)
    result.space_name = notice.space.name
    result.space_type = notice.space.type
    result.is_expired = bool(notice.expires_at and notice.expires_at <= now)
    return result


@router.get("/notices/search", response_model=list[NoticeResponse])
def search_notices(
    q: str = Query("", description="Search query string"),
    category: NoticeCategory | None = None,
    space_id: int | None = None,
    include_expired: bool = False,
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=100),
    db: Session = Depends(get_db),
):
    now = get_utc_now()
    query = db.query(Notice).options(selectinload(Notice.space)).join(Space).filter(
        Space.is_active == True,
        Notice.is_hidden == False,
        Notice.is_draft == False,
    )
    if q and q.strip():
        pattern = f"%{q.strip()[:100]}%"
        query = query.filter(or_(Notice.title.ilike(pattern), Notice.description.ilike(pattern)))
    if not include_expired:
        query = query.filter(or_(Notice.expires_at == None, Notice.expires_at > now))
    if category:
        query = query.filter(Notice.category == category)
    if space_id:
        query = query.filter(Notice.space_id == space_id)
    notices = query.order_by(Notice.is_important.desc(), Notice.created_at.desc(), Notice.id.desc()).offset((page - 1) * limit).limit(limit).all()
    return [_notice_response(n) for n in notices]


@router.get("/notices/{notice_id}", response_model=NoticeResponse)
def get_notice_by_id(notice_id: int, db: Session = Depends(get_db)):
    notice = db.query(Notice).filter(
        Notice.id == notice_id, Notice.is_hidden == False, Notice.is_draft == False,
    ).first()
    if not notice or not notice.space.is_active:
        raise HTTPException(404, "Notice not found")
    return _notice_response(notice)


@router.get("/search")
def unified_search(
    q: str = Query("", max_length=100),
    limit: int = Query(20, ge=1, le=50),
    include_expired: bool = False,
    db: Session = Depends(get_db),
):
    """Unified search over official notices and moderated campus services.

    Private `contact` values are never searched or returned. If the query is
    empty, the most recent public records are returned.
    """
    from backend.routers.campus_router import public_query, safe_search_clause, serialize

    now = get_utc_now()
    notices_q = db.query(Notice).options(selectinload(Notice.space)).join(Space).filter(
        Space.is_active == True, Notice.is_hidden == False, Notice.is_draft == False,
    )
    if q.strip():
        pattern = "%" + q.strip()[:100] + "%"
        notices_q = notices_q.filter(or_(Notice.title.ilike(pattern), Notice.description.ilike(pattern)))
    if not include_expired:
        notices_q = notices_q.filter(or_(Notice.expires_at == None, Notice.expires_at > now))
    notices = notices_q.order_by(Notice.is_important.desc(), Notice.created_at.desc()).limit(limit).all()

    listings_q = public_query(db)
    if q.strip():
        listings_q = listings_q.filter(safe_search_clause(None, q.strip()))
    listings = listings_q.order_by(CampusListing.created_at.desc()).limit(limit).all()

    return {
        "query": q.strip(),
        "notices": [_notice_response(n).model_dump() for n in notices],
        "listings": [serialize(r) for r in listings],
        "total": len(notices) + len(listings),
    }
