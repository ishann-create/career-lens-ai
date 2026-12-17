"""Signed, session-bound CSRF tokens and their host-only cookie helpers."""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import Request, Response

from app.core.auth_config import get_auth_settings
from app.core import csrf_config
from app.core.csrf_config import CsrfSettings
from app.security.tokens import ensure_aware_utc, hash_session_token


_MAX_TOKEN_LENGTH = 512
_NONCE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,64}$")
_SIGNATURE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


class CsrfTokenError(ValueError):
    """Raised when a CSRF token cannot be safely generated."""


def _binding_key(secret_key: bytes, session_token: str | None) -> bytes:
    """Derive an isolated signing key for anonymous or one session context."""
    if session_token is None:
        context = b"career-lens-ai/csrf/v1/anonymous"
    else:
        context = b"career-lens-ai/csrf/v1/session\x00" + hash_session_token(
            session_token
        )
    return hmac.new(secret_key, context, hashlib.sha256).digest()


def _encode_urlsafe(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def generate_csrf_token(
    *,
    session_token: str | None = None,
    settings: CsrfSettings | None = None,
    now: datetime | None = None,
) -> str:
    """Create a nonce-bearing token signed for one anonymous or session context."""
    configured = settings or csrf_config.get_csrf_settings()
    issued_at = int(ensure_aware_utc(now or datetime.now(UTC)).timestamp())
    expires_at = issued_at + configured.token_ttl_seconds
    nonce = secrets.token_urlsafe(24)
    message = f"v1.{issued_at}.{expires_at}.{nonce}"
    signature = hmac.new(
        _binding_key(configured.secret_key, session_token),
        message.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{message}.{_encode_urlsafe(signature)}"


def validate_csrf_token(
    token: object,
    *,
    session_token: str | None = None,
    settings: CsrfSettings | None = None,
    now: datetime | None = None,
) -> bool:
    """Validate encoding, signed lifetime, nonce, and session-specific HMAC."""
    if not isinstance(token, str) or not token or len(token) > _MAX_TOKEN_LENGTH:
        return False
    parts = token.split(".")
    if len(parts) != 5 or parts[0] != "v1":
        return False
    _, issued_text, expires_text, nonce, signature_text = parts
    if (
        not issued_text.isascii()
        or not issued_text.isdecimal()
        or not expires_text.isascii()
        or not expires_text.isdecimal()
        or not _NONCE_PATTERN.fullmatch(nonce)
        or not _SIGNATURE_PATTERN.fullmatch(signature_text)
    ):
        return False
    try:
        issued_at = int(issued_text)
        expires_at = int(expires_text)
        current_time = int(ensure_aware_utc(now or datetime.now(UTC)).timestamp())
        configured = settings or csrf_config.get_csrf_settings()
        binding_key = _binding_key(configured.secret_key, session_token)
        expected = _encode_urlsafe(
            hmac.new(
                binding_key,
                ".".join(parts[:4]).encode("ascii"),
                hashlib.sha256,
            ).digest()
        )
    except (TypeError, ValueError, OverflowError):
        return False

    if (
        str(issued_at) != issued_text
        or str(expires_at) != expires_text
        or issued_at > current_time
        or expires_at <= current_time
        or expires_at <= issued_at
        or expires_at - issued_at > configured.token_ttl_seconds
    ):
        return False
    return hmac.compare_digest(expected.encode("ascii"), signature_text.encode("ascii"))


def _origin_from_url(value: str, *, is_origin_header: bool) -> str | None:
    """Return a canonical web origin from Origin or Referer header data."""
    if value == "null":
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or is_origin_header and (parsed.path or parsed.query or parsed.fragment)
    ):
        return None
    hostname = parsed.hostname.lower()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    is_default_port = (parsed.scheme.lower() == "http" and port == 80) or (
        parsed.scheme.lower() == "https" and port == 443
    )
    host = hostname if port is None or is_default_port else f"{hostname}:{port}"
    return f"{parsed.scheme.lower()}://{host}"


def is_trusted_request_origin(request: Request, settings: CsrfSettings) -> bool:
    """Require a trusted exact Origin, or a trusted Referer when Origin is absent."""
    origin_header = request.headers.get("origin")
    if origin_header is not None:
        origin = _origin_from_url(origin_header, is_origin_header=True)
    else:
        referer_header = request.headers.get("referer")
        origin = (
            _origin_from_url(referer_header, is_origin_header=False)
            if referer_header is not None
            else None
        )
    return origin is not None and origin in settings.trusted_origins


def set_csrf_cookie(
    response: Response,
    token: str,
    *,
    settings: CsrfSettings | None = None,
) -> None:
    """Set a host-only HttpOnly CSRF cookie matching auth cookie attributes."""
    configured = settings or csrf_config.get_csrf_settings()
    auth_settings = get_auth_settings()
    expires_at = datetime.now(UTC) + timedelta(seconds=configured.token_ttl_seconds)
    response.set_cookie(
        key=configured.cookie_name,
        value=token,
        max_age=configured.token_ttl_seconds,
        expires=expires_at,
        path=auth_settings.cookie_path,
        secure=auth_settings.cookie_secure,
        httponly=True,
        samesite=auth_settings.cookie_samesite,
    )


def clear_csrf_cookie(
    response: Response,
    *,
    settings: CsrfSettings | None = None,
) -> None:
    """Delete the host-only CSRF cookie using its original security attributes."""
    configured = settings or csrf_config.get_csrf_settings()
    auth_settings = get_auth_settings()
    response.delete_cookie(
        key=configured.cookie_name,
        path=auth_settings.cookie_path,
        domain=None,
        secure=auth_settings.cookie_secure,
        httponly=True,
        samesite=auth_settings.cookie_samesite,
    )
