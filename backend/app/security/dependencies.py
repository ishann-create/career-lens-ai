"""Reusable FastAPI dependency for cookie-authenticated requests."""

from collections.abc import Generator
from datetime import UTC, datetime

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.core.auth_config import AuthConfigurationError
from app.core.config import DatabaseConfigurationError
from app.db.session import get_db
from app.models import User, UserSession
from app.security.cookies import read_session_cookie
from app.security.tokens import (
    hash_session_token,
    is_session_expired,
    session_token_matches,
)


_UNAUTHORIZED_DETAIL = "Authentication required."


def _unauthorized() -> HTTPException:
    """Build the same safe response for every authentication failure."""
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=_UNAUTHORIZED_DETAIL,
        headers={"WWW-Authenticate": "Session"},
    )


def get_authenticated_db(request: Request) -> Generator[Session | None, None, None]:
    """Open a DB session only when a well-formed session cookie is present."""
    try:
        token = read_session_cookie(request)
    except AuthConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None
    if token is None:
        yield None
        return
    try:
        yield from get_db()
    except (DatabaseConfigurationError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None


def get_logout_db(request: Request) -> Generator[Session | None, None, None]:
    """Skip database setup for absent or malformed cookies during logout."""
    try:
        token = read_session_cookie(request)
    except AuthConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None

    if token is None:
        yield None
        return

    try:
        yield from get_db()
    except (DatabaseConfigurationError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None


def authenticate_session_token(
    session: Session,
    token: str,
    *,
    now: datetime | None = None,
) -> User:
    """Resolve a valid, unexpired session token to its active user."""
    try:
        token_hash = hash_session_token(token)
    except (TypeError, ValueError):
        raise _unauthorized() from None

    statement = (
        select(UserSession)
        .options(joinedload(UserSession.user))
        .where(UserSession.token_hash == token_hash)
    )
    user_session = session.scalar(statement)
    if user_session is None:
        raise _unauthorized()

    try:
        matches = session_token_matches(token, user_session.token_hash)
        expired = is_session_expired(
            user_session.expires_at,
            now=now or datetime.now(UTC),
        )
    except (TypeError, ValueError):
        raise _unauthorized() from None

    user = user_session.user
    if (
        not matches
        or expired
        or user_session.revoked_at is not None
        or user is None
        or not user.is_active
    ):
        raise _unauthorized()
    return user


def get_current_user(
    request: Request,
    session: Session | None = Depends(get_authenticated_db),
) -> User:
    """Read the configured cookie and return its active, authenticated user."""
    try:
        token = read_session_cookie(request)
    except AuthConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None

    if token is None or session is None:
        raise _unauthorized()

    try:
        return authenticate_session_token(session, token)
    except HTTPException:
        raise
    except SQLAlchemyError:
        try:
            session.rollback()
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None
    except Exception:
        try:
            session.rollback()
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None
