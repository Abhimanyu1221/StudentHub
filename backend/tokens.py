"""Opaque, expiring, single-use account tokens.

Only SHA-256 hashes are stored. Token consumption is performed under a row
lock where the database supports it so two concurrent requests cannot both
redeem a link.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.orm import Session

from backend.models import AuthToken, User, get_utc_now


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_token(db: Session, user_id: int, kind: str, ttl_minutes: int) -> str:
    """Invalidate older unused tokens of the same kind and return a new raw token."""
    now = get_utc_now()
    db.query(AuthToken).filter(
        AuthToken.user_id == user_id,
        AuthToken.kind == kind,
        AuthToken.used_at.is_(None),
    ).update({"used_at": now}, synchronize_session=False)
    raw = secrets.token_urlsafe(32)
    db.add(AuthToken(
        user_id=user_id,
        kind=kind,
        token_hash=_digest(raw),
        expires_at=now + timedelta(minutes=ttl_minutes),
    ))
    db.flush()
    return raw


def consume_token(db: Session, raw_token: str, kind: str) -> User | None:
    if not raw_token or len(raw_token) > 200:
        return None
    now = get_utc_now()
    token = (
        db.query(AuthToken)
        .filter(AuthToken.token_hash == _digest(raw_token), AuthToken.kind == kind)
        .with_for_update()
        .first()
    )
    if not token or token.used_at is not None or token.expires_at <= now:
        return None
    token.used_at = now
    user = db.get(User, token.user_id)
    if not user or not user.is_active and kind == "password_reset":
        # A disabled account cannot be recovered through a public reset link.
        return None
    return user
