"""Persistence helpers for authentication sessions."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import UserSession


def add_user_session(
    session: Session,
    *,
    user_id: UUID,
    token_hash: bytes,
    expires_at: datetime,
) -> UserSession:
    """Add and flush a session containing only the token digest."""
    user_session = UserSession(
        user_id=user_id,
        token_hash=token_hash,
        expires_at=expires_at,
        revoked_at=None,
    )
    session.add(user_session)
    session.flush()
    return user_session


def revoke_unexpired_session(
    session: Session,
    *,
    token_hash: bytes,
    revoked_at: datetime,
) -> None:
    """Atomically revoke only this unexpired, not-yet-revoked session.

    The conditional update makes concurrent logout requests safe and leaves an
    existing ``revoked_at`` value unchanged.
    """
    statement = (
        update(UserSession)
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > revoked_at,
        )
        .values(revoked_at=revoked_at)
    )
    session.execute(statement)
