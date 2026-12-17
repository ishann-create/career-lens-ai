"""Opaque browser-session tokens and expiration helpers."""

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

from app.core.auth_config import AuthSettings, get_auth_settings


# 32 bytes encoded as unpadded URL-safe Base64 take at least 43 characters.
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43,1024}$")


class SessionTokenError(ValueError):
    """Raised for invalid token values without including the value in the message."""


def is_valid_session_token(token: object) -> bool:
    """Return whether a value has the URL-safe format used by token_urlsafe."""
    return isinstance(token, str) and _TOKEN_PATTERN.fullmatch(token) is not None


def generate_session_token(*, settings: AuthSettings | None = None) -> str:
    """Generate a fresh opaque token with at least 256 bits of entropy."""
    configured = settings or get_auth_settings()
    return secrets.token_urlsafe(configured.session_token_bytes)


def hash_session_token(token: str) -> bytes:
    """Return the 32-byte SHA-256 digest intended for database storage."""
    if not is_valid_session_token(token):
        raise SessionTokenError("Session token is invalid.")
    return hashlib.sha256(token.encode("ascii")).digest()


def session_token_matches(token: str, expected_digest: bytes) -> bool:
    """Compare a presented token to a stored digest without timing leaks."""
    if (
        not isinstance(expected_digest, bytes)
        or len(expected_digest) != hashlib.sha256().digest_size
    ):
        return False
    if not is_valid_session_token(token):
        return False
    return hmac.compare_digest(hash_session_token(token), expected_digest)


def ensure_aware_utc(value: datetime, label: str = "Datetime") -> datetime:
    """Validate timezone information and normalize the value to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be timezone-aware.")
    return value.astimezone(UTC)


def calculate_session_expiration(
    *,
    now: datetime | None = None,
    settings: AuthSettings | None = None,
) -> datetime:
    """Return a timezone-aware UTC expiration using the configured lifetime."""
    configured = settings or get_auth_settings()
    current_time = ensure_aware_utc(now or datetime.now(UTC), "Current time")
    return current_time + timedelta(minutes=configured.session_expire_minutes)


def is_session_expired(
    expires_at: datetime,
    *,
    now: datetime | None = None,
) -> bool:
    """Treat a session as expired exactly at its expiration timestamp."""
    expiration = ensure_aware_utc(expires_at, "Expiration time")
    current_time = ensure_aware_utc(now or datetime.now(UTC), "Current time")
    return current_time >= expiration
