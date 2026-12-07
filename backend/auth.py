import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User, UserRole
from backend.schemas import TokenData

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login", auto_error=False)

SESSION_COOKIE = "studenthub_session"
CSRF_COOKIE = "studenthub_csrf"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return len(plain_password.encode()) <= 72 and pwd_context.verify(plain_password, hashed_password)
    except ValueError:
        return False


def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now, "jti": secrets.token_urlsafe(12)})
    return jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.ALGORITHM)


def _csrf_ok(request: Request) -> bool:
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return True
    csrf = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get("X-CSRF-Token", "")
    return bool(csrf and header and secrets.compare_digest(csrf, header))


def get_current_user(request: Request, token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    if not token:
        token = request.cookies.get(SESSION_COOKIE)
        if token and not _csrf_ok(request):
            raise HTTPException(403, "CSRF validation failed")
    if not token:
        raise HTTPException(401, "Authentication required")

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.ALGORITHM])
        username: str = payload.get("sub")
        role_str: str = payload.get("role")
        space_id: Optional[int] = payload.get("space_id")
        if not username or not role_str:
            raise credentials_exception
        token_data = TokenData(username=username, role=UserRole(role_str), space_id=space_id)
    except (JWTError, ValueError):
        raise credentials_exception

    user = db.query(User).filter(User.username == token_data.username).first()
    if user is None or not user.is_active or payload.get("ver") != user.session_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked or account unavailable",
        )
    if (
        user.role == UserRole.STUDENT
        and settings.REQUIRE_EMAIL_VERIFICATION
        and not user.email_verified
    ):
        raise HTTPException(403, "Email address has not been verified")
    return user


def require_super_admin(current_user: User = Depends(get_current_user)) -> User:
    if current_user.must_change_password:
        raise HTTPException(403, "Change your temporary password first")
    if current_user.role != UserRole.SUPER_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Super Admin role required",
        )
    return current_user


def require_space_manager(current_user: User = Depends(get_current_user)) -> User:
    if current_user.must_change_password:
        raise HTTPException(403, "Change your temporary password first")
    if current_user.role not in [UserRole.SPACE_MANAGER, UserRole.SUPER_ADMIN]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: Manager or Admin role required",
        )
    return current_user


def require_student(current_user: User = Depends(get_current_user)) -> User:
    if current_user.role != UserRole.STUDENT:
        raise HTTPException(403, "Student role required")
    return current_user


def verify_space_access(space_id: int, current_user: User = Depends(get_current_user)):
    if current_user.role == UserRole.SUPER_ADMIN:
        return True
    if current_user.space_id != space_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access forbidden: You are not authorized to manage this Space",
        )
    return True
