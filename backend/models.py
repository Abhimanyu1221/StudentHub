import enum
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, DateTime, ForeignKey, Enum, JSON, Index,
)
from sqlalchemy.orm import relationship
from backend.database import Base


class UserRole(str, enum.Enum):
    STUDENT = "STUDENT"
    SUPER_ADMIN = "SUPER_ADMIN"
    SPACE_MANAGER = "SPACE_MANAGER"


class SpaceType(str, enum.Enum):
    COLLEGE = "COLLEGE"
    DEPARTMENT = "DEPARTMENT"
    STUDENT_COMMUNITY = "STUDENT_COMMUNITY"
    ACADEMIC = "ACADEMIC"
    ACCOMMODATION = "ACCOMMODATION"
    LOST_AND_FOUND = "LOST_AND_FOUND"
    OPPORTUNITIES = "OPPORTUNITIES"
    EVENTS = "EVENTS"
    GENERAL = "GENERAL"


class NoticeCategory(str, enum.Enum):
    GENERAL = "GENERAL"
    ACADEMIC = "ACADEMIC"
    EXAM = "EXAM"
    ASSIGNMENT = "ASSIGNMENT"
    EVENT = "EVENT"
    OPPORTUNITY = "OPPORTUNITY"
    STUDY_MATERIAL = "STUDY_MATERIAL"
    ACCOMMODATION = "ACCOMMODATION"
    LOST_AND_FOUND = "LOST_AND_FOUND"
    BUY_SELL = "BUY_SELL"
    OTHER = "OTHER"


def get_utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    session_version = Column(Integer, nullable=False, default=0)
    must_change_password = Column(Boolean, nullable=False, default=False)
    role = Column(Enum(UserRole), nullable=False, default=UserRole.SPACE_MANAGER)
    space_id = Column(Integer, ForeignKey("spaces.id"), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    email_verified = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)

    # Contact Details & Bio
    full_name = Column(String, nullable=True)
    email = Column(String, nullable=True, index=True)
    office_location = Column(String, nullable=True)
    bio = Column(Text, nullable=True)

    # Relationships
    space = relationship("Space", back_populates="managers", foreign_keys=[space_id])
    created_notices = relationship("Notice", back_populates="author")


class AuthToken(Base):
    """Single-use, expiring verification and password-reset tokens.

    Only a SHA-256 digest of the token is persisted, so a database leak does not
    expose usable links.
    """

    __tablename__ = "auth_tokens"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)


class Space(Base):
    __tablename__ = "spaces"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    description = Column(Text, nullable=False)
    college = Column(String, nullable=False, default="Fergusson College (Autonomous), Pune")
    type = Column(Enum(SpaceType), nullable=False, default=SpaceType.DEPARTMENT)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)

    # Community-space metadata (optional for ordinary notice boards)
    is_verified = Column(Boolean, default=False, nullable=False)
    cover_image = Column(String(80), nullable=True)
    coordinator = Column(String(160), nullable=True)
    join_url = Column(String(500), nullable=True)

    # Relationships
    managers = relationship("User", back_populates="space", foreign_keys="[User.space_id]")
    notices = relationship("Notice", back_populates="space", cascade="all, delete-orphan")


class Notice(Base):
    __tablename__ = "notices"

    id = Column(Integer, primary_key=True, index=True)
    space_id = Column(Integer, ForeignKey("spaces.id"), index=True, nullable=False)
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    title = Column(String, index=True, nullable=False)
    description = Column(Text, nullable=False)
    category = Column(Enum(NoticeCategory), nullable=False, default=NoticeCategory.GENERAL)
    is_important = Column(Boolean, default=False, nullable=False)
    attachment_url = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    is_hidden = Column(Boolean, default=False, nullable=False)
    is_draft = Column(Boolean, default=False, nullable=False, index=True)
    is_demo = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)
    updated_at = Column(DateTime, default=get_utc_now, onupdate=get_utc_now, nullable=False)

    # Relationships
    space = relationship("Space", back_populates="notices")
    author = relationship("User", back_populates="created_notices")


class NoticeFile(Base):
    """Ownership record for official-notice attachments."""

    __tablename__ = "notice_files"

    name = Column(String(80), primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    size = Column(Integer, nullable=False)
    original_name = Column(String(255), nullable=True)
    content_type = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)


class SpaceRequest(Base):
    __tablename__ = "space_requests"
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    description = Column(Text, nullable=False)
    email = Column(String(254), nullable=False)
    status = Column(String(20), nullable=False, default="pending")
    kind = Column(String(30), nullable=False, default="space")
    created_at = Column(DateTime, default=get_utc_now, nullable=False)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(Integer, primary_key=True)
    actor_id = Column(Integer, nullable=True)
    action = Column(String(100), nullable=False)
    target = Column(String(200), nullable=False)
    detail = Column(String(500), nullable=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)


class CampusListing(Base):
    __tablename__ = "campus_listings"
    id = Column(Integer, primary_key=True)
    space_id = Column(Integer, ForeignKey("spaces.id"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(30), nullable=False, index=True)
    title = Column(String(160), nullable=False, index=True)
    description = Column(Text, nullable=False)
    details = Column(JSON, nullable=False, default=dict)
    files = Column(JSON, nullable=False, default=list)
    moderation = Column(String(20), nullable=False, default="pending", index=True)
    status = Column(String(30), nullable=False, index=True)
    reason = Column(Text, nullable=False, default="")
    expires_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)
    updated_at = Column(DateTime, default=get_utc_now, onupdate=get_utc_now, nullable=False)
    demo = Column(Boolean, default=False, nullable=False, index=True)

    __table_args__ = (
        Index("ix_campus_public_feed", "kind", "moderation", "status", "expires_at"),
        Index("ix_campus_owner_moderation", "owner_id", "moderation"),
    )


class CampusFile(Base):
    __tablename__ = "campus_files"
    name = Column(String(80), primary_key=True)
    owner_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    size = Column(Integer, nullable=False)
    original_name = Column(String(255), nullable=True)
    content_type = Column(String(100), nullable=True)
    sha256 = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)


class CampusRequest(Base):
    __tablename__ = "campus_requests"
    id = Column(Integer, primary_key=True)
    listing_id = Column(Integer, ForeignKey("campus_listings.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String(20), nullable=False, index=True)
    message = Column(String(1000), nullable=False)
    status = Column(String(20), default="pending", nullable=False, index=True)
    # Claim identity verification fields (private; only the claimant and moderators see them)
    claimant_name = Column(String(120), nullable=True)
    claimant_roll_no = Column(String(60), nullable=True)
    claimant_email = Column(String(254), nullable=True)
    proof = Column(String(1000), nullable=True)
    identity_verified = Column(Boolean, nullable=False, default=False)
    resolution_note = Column(String(1000), nullable=True)
    reviewed_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=get_utc_now, nullable=False)

    __table_args__ = (
        Index("ix_campus_request_listing_status", "listing_id", "status"),
    )


class CampusSave(Base):
    __tablename__ = "campus_saves"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    listing_id = Column(Integer, ForeignKey("campus_listings.id"), primary_key=True)


class NoticeSave(Base):
    __tablename__ = "notice_saves"
    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True)
    notice_id = Column(Integer, ForeignKey("notices.id"), primary_key=True)
