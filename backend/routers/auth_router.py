import logging
import re
import secrets
import time
from collections import OrderedDict
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from backend.auth import (
    create_access_token, get_current_user, get_password_hash, verify_password,
    SESSION_COOKIE, CSRF_COOKIE,
)
from backend import ratelimit
from backend.config import settings
from backend.database import get_db
from backend.emailer import send_email, verification_email, password_reset_email, smtp_configured
from backend.models import AuditEvent, User, UserRole
from backend.schemas import LoginRequest, Token, UserResponse
from backend.tokens import consume_token, issue_token

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

# Kept for compatibility with rc5 tests and process-local login throttling.
attempts = OrderedDict()
lock = Lock()
logger = logging.getLogger(__name__)


def limit_login(key):
    now = time.monotonic()
    with lock:
        while attempts and next(iter(attempts.values()))[0] <= now - 60:
            attempts.popitem(last=False)
        start, count = attempts.get(key, (now, 0))
        if count >= settings.LOGIN_ATTEMPTS_PER_MINUTE or (key not in attempts and len(attempts) >= 10000):
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": "60"})
        attempts[key] = (start, count + 1)


def _set_session_cookies(response: Response, token: str) -> None:
    secure = settings.ENVIRONMENT == "production"
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, secure=secure,
        samesite="strict", max_age=max_age, path="/",
    )
    response.set_cookie(
        CSRF_COOKIE, secrets.token_urlsafe(32), httponly=False, secure=secure,
        samesite="strict", max_age=max_age, path="/",
    )


def _clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


@router.post("/login", response_model=Token)
def login(credentials: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    limit_login(request.client.host if request.client else "unknown")
    user = db.query(User).filter(User.username == credentials.username).first()
    if not user or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not user.is_active:
        if user.role == UserRole.STUDENT and not user.email_verified:
            raise HTTPException(403, "Email address has not been verified. Check your verification email or contact the college administrator.")
        raise HTTPException(403, "Account has been suspended by the administrator")
    if user.role == UserRole.STUDENT and settings.REQUIRE_EMAIL_VERIFICATION and not user.email_verified:
        raise HTTPException(403, "Email address has not been verified")

    logger.info("Successful login for user id=%s", user.id)
    db.add(AuditEvent(actor_id=user.id, action="auth.login", target=str(user.id)))
    db.commit()
    access_token = create_access_token(
        data={"sub": user.username, "role": user.role.value, "space_id": user.space_id, "ver": user.session_version}
    )

    browser = request.headers.get("X-StudentHub-Client") == "browser"
    if browser:
        _set_session_cookies(response, access_token)
    return Token(
        access_token=None if browser else access_token,
        token_type="bearer",
        role=user.role,
        username=user.username,
        space_id=user.space_id,
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


class PasswordChange(BaseModel):
    old_password: str = Field(min_length=1, max_length=72)
    new_password: str = Field(min_length=12, max_length=72)


@router.post("/change-password")
def change_password(data: PasswordChange, response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if (
        not verify_password(data.old_password, user.password_hash)
        or not 12 <= len(data.new_password.encode()) <= 72
        or data.old_password == data.new_password
    ):
        raise HTTPException(400, "Invalid current or new password")
    user.password_hash = get_password_hash(data.new_password)
    user.must_change_password = False
    user.session_version += 1
    db.add(AuditEvent(actor_id=user.id, action="auth.password_change", target=str(user.id)))
    db.commit()
    _clear_session_cookies(response)
    return {"message": "Password changed; sign in again"}


@router.post("/logout")
def logout(response: Response, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.session_version += 1
    db.add(AuditEvent(actor_id=user.id, action="auth.logout", target=str(user.id)))
    db.commit()
    _clear_session_cookies(response)
    return {"message": "Signed out"}


# ---------- Email verification ----------

@router.get("/verify-email")
def verify_email(token: str, db: Session = Depends(get_db)):
    user = consume_token(db, token, "email_verify")
    if not user:
        raise HTTPException(400, "This verification link is invalid, expired or already used")
    user.email_verified = True
    user.is_active = True
    user.session_version += 1
    db.add(AuditEvent(actor_id=user.id, action="auth.email_verified", target=str(user.id)))
    db.commit()
    return {"message": "Email verified. You can now sign in."}


class ResendVerification(BaseModel):
    username: str = Field(min_length=1, max_length=50)


@router.post("/resend-verification")
def resend_verification(data: ResendVerification, request: Request, db: Session = Depends(get_db)):
    ratelimit.check(
        "resend:" + (request.client.host if request.client else "unknown"),
        settings.PASSWORD_RESET_PER_HOUR, 3600,
    )
    user = db.query(User).filter(User.username == data.username, User.role == UserRole.STUDENT).first()
    if not user or user.email_verified or not user.email:
        return {
            "message": "If the account exists and still needs verification, a new link will be sent.",
            "email_status": "sent" if smtp_configured() else "not_configured",
        }
    raw = issue_token(db, user.id, "email_verify", settings.EMAIL_VERIFY_TOKEN_MINUTES)
    db.commit()
    subject, body = verification_email(raw)
    delivery = send_email(user.email, subject, body)
    return {
        "message": "If the account exists and still needs verification, a new link will be sent.",
        "email_status": delivery["status"],
        "email_status_message": delivery["message"],
    }


# ---------- Password recovery ----------

class ForgotPassword(BaseModel):
    username: str = Field(min_length=1, max_length=50)


@router.post("/forgot-password")
def forgot_password(data: ForgotPassword, request: Request, db: Session = Depends(get_db)):
    ratelimit.check(
        "forgot:" + (request.client.host if request.client else "unknown"),
        settings.PASSWORD_RESET_PER_HOUR, 3600,
    )
    generic = "If the account exists, password reset instructions have been prepared."
    if not smtp_configured():
        return {
            "message": "Email delivery is not configured on this server. Contact the college administrator for an assisted password reset.",
            "email_status": "not_configured",
        }
    user = db.query(User).filter(User.username == data.username, User.is_active == True).first()
    if not user or not user.email:
        return {"message": generic, "email_status": "sent"}
    raw = issue_token(db, user.id, "password_reset", settings.PASSWORD_RESET_TOKEN_MINUTES)
    db.add(AuditEvent(actor_id=user.id, action="auth.password_reset_requested", target=str(user.id)))
    db.commit()
    subject, body = password_reset_email(raw)
    delivery = send_email(user.email, subject, body)
    return {"message": generic, "email_status": delivery["status"], "email_status_message": delivery["message"]}


class ResetPassword(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=12, max_length=72)


@router.post("/reset-password")
def reset_password(data: ResetPassword, request: Request, db: Session = Depends(get_db)):
    ratelimit.check(
        "reset:" + (request.client.host if request.client else "unknown"),
        settings.PASSWORD_RESET_PER_HOUR, 3600,
    )
    if not 12 <= len(data.new_password.encode()) <= 72:
        raise HTTPException(400, "Password must be 12–72 UTF-8 bytes")
    user = consume_token(db, data.token, "password_reset")
    if not user:
        raise HTTPException(400, "This reset link is invalid, expired or already used")
    user.password_hash = get_password_hash(data.new_password)
    user.must_change_password = False
    user.session_version += 1
    db.add(AuditEvent(actor_id=user.id, action="auth.password_reset", target=str(user.id)))
    db.commit()
    return {"message": "Password reset. Sign in with the new password."}


# ---------- Profile ----------

class ProfileUpdate(BaseModel):
    full_name: str = Field(min_length=2, max_length=100)
    email: str = Field(default="", max_length=254)

    @field_validator("email")
    @classmethod
    def email_shape(cls, value):
        if value and not re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", value):
            raise ValueError("Invalid email")
        return value


@router.patch("/profile", response_model=UserResponse)
def update_profile(data: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.full_name = data.full_name.strip()
    email_status = None
    if data.email and data.email.lower() != (user.email or "").lower():
        if db.query(User).filter(User.email == data.email.lower(), User.id != user.id).first():
            raise HTTPException(409, "Email is already registered")
        user.email = data.email.lower()
        if user.role == UserRole.STUDENT:
            user.email_verified = False
            user.session_version += 1
            raw = issue_token(db, user.id, "email_verify", settings.EMAIL_VERIFY_TOKEN_MINUTES)
            subject, body = verification_email(raw)
            email_status = send_email(user.email, subject, body)["status"]
    db.add(AuditEvent(actor_id=user.id, action="profile.update", target=str(user.id)))
    db.commit()
    db.refresh(user)
    if email_status:
        # The model response cannot carry transient fields; the profile endpoint
        # in the campus router reports delivery status for the UI.
        logger.info("Profile email change delivery status=%s user id=%s", email_status, user.id)
    return user
