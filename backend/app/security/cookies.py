"""FastAPI response and request helpers for opaque session cookies."""

from datetime import UTC, datetime
from math import floor

from fastapi import Request, Response

from app.core.auth_config import AuthSettings, get_auth_settings
from app.security.tokens import ensure_aware_utc, is_valid_session_token


def set_session_cookie(
    response: Response,
    token: str,
    expires_at: datetime,
    *,
    settings: AuthSettings | None = None,
    now: datetime | None = None,
) -> None:
    """Issue the raw token only as a secure cookie, bounded by server expiry."""
    configured = settings or get_auth_settings()
    if not is_valid_session_token(token):
        raise ValueError("Session token is invalid.")

    expiration = ensure_aware_utc(expires_at, "Expiration time")
    current_time = ensure_aware_utc(now or datetime.now(UTC), "Current time")
    max_age = floor((expiration - current_time).total_seconds())
    if max_age <= 0:
        raise ValueError("An expired session cannot be issued as a cookie.")

    response.set_cookie(
        key=configured.session_cookie_name,
        value=token,
        max_age=max_age,
        expires=expiration,
        path=configured.cookie_path,
        secure=configured.cookie_secure,
        httponly=True,
        samesite=configured.cookie_samesite,
    )


def clear_session_cookie(
    response: Response,
    *,
    settings: AuthSettings | None = None,
) -> None:
    """Delete the session cookie using the same host-only path and flags."""
    configured = settings or get_auth_settings()
    response.delete_cookie(
        key=configured.session_cookie_name,
        path=configured.cookie_path,
        domain=None,
        secure=configured.cookie_secure,
        httponly=True,
        samesite=configured.cookie_samesite,
    )


def read_session_cookie(
    request: Request,
    *,
    settings: AuthSettings | None = None,
) -> str | None:
    """Read a well-formed token from the configured cookie name, if present."""
    configured = settings or get_auth_settings()
    token = request.cookies.get(configured.session_cookie_name)
    return token if is_valid_session_token(token) else None
