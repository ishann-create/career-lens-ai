"""Business logic for verifying credentials and creating sessions."""

import secrets
from dataclasses import dataclass, field
from datetime import datetime
from threading import Lock

from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.auth_config import (
    AuthConfigurationError,
    AuthSettings,
    get_auth_settings,
)
from app.repositories.sessions import add_user_session
from app.repositories.users import find_user_by_normalized_email
from app.schemas.auth import RegisteredUserResponse
from app.security.passwords import (
    PasswordSecurityError,
    hash_password,
    verify_password,
)
from app.security.tokens import (
    calculate_session_expiration,
    generate_session_token,
    hash_session_token,
)
from app.services.registration_service import normalize_email_address


class InvalidCredentialsError(ValueError):
    """Raised for every user-facing credential rejection."""


class LoginDatabaseUnavailable(RuntimeError):
    """Raised when the database is unavailable during login."""


class LoginInternalError(RuntimeError):
    """Raised for an unexpected login failure without sensitive details."""


@dataclass(frozen=True)
class LoginResult:
    """Public account plus cookie-only session values after a successful commit."""

    user: RegisteredUserResponse
    session_token: str = field(repr=False)
    expires_at: datetime


_dummy_hash: str | None = None
_dummy_hash_lock = Lock()


def _get_dummy_hash(settings: AuthSettings) -> str:
    """Create one process-local dummy Argon2 hash for unknown accounts."""
    global _dummy_hash
    if _dummy_hash is None:
        with _dummy_hash_lock:
            if _dummy_hash is None:
                dummy_password = secrets.token_urlsafe(96)[
                    : settings.password_min_length
                ]
                _dummy_hash = hash_password(dummy_password, settings=settings)
    return _dummy_hash


def _rollback(session: Session) -> None:
    """Best-effort rollback, returning only sanitized errors."""
    try:
        session.rollback()
    except DBAPIError:
        raise LoginDatabaseUnavailable(
            "Authentication is temporarily unavailable."
        ) from None
    except Exception:
        raise LoginInternalError("Authentication could not be completed.") from None


def login_user(
    session: Session,
    *,
    email: str,
    password: str,
    settings: AuthSettings | None = None,
) -> LoginResult:
    """Verify credentials and commit a fresh digest-only browser session."""
    normalized_email = normalize_email_address(email)
    try:
        configured = settings or get_auth_settings()
    except AuthConfigurationError:
        raise LoginInternalError("Authentication could not be completed.") from None

    try:
        # Initialize the dummy verifier before account lookup so the first
        # login request has similar setup work for known and unknown emails.
        dummy_hash = _get_dummy_hash(configured)
        user = find_user_by_normalized_email(session, normalized_email)
        if user is None or not user.is_active:
            verify_password(password, dummy_hash)
            _rollback(session)
            raise InvalidCredentialsError("Invalid email or password.")

        if not verify_password(password, user.password_hash):
            _rollback(session)
            raise InvalidCredentialsError("Invalid email or password.")

        token = generate_session_token(settings=configured)
        expires_at = calculate_session_expiration(settings=configured)
        add_user_session(
            session,
            user_id=user.id,
            token_hash=hash_session_token(token),
            expires_at=expires_at,
        )
        public_user = RegisteredUserResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email_normalized,
            created_at=user.created_at,
        )
        session.commit()
        return LoginResult(
            user=public_user,
            session_token=token,
            expires_at=expires_at,
        )
    except InvalidCredentialsError:
        raise
    except DBAPIError:
        _rollback(session)
        raise LoginDatabaseUnavailable(
            "Authentication is temporarily unavailable."
        ) from None
    except PasswordSecurityError:
        _rollback(session)
        raise LoginInternalError("Authentication could not be completed.") from None
    except SQLAlchemyError:
        _rollback(session)
        raise LoginInternalError("Authentication could not be completed.") from None
    except Exception:
        _rollback(session)
        raise LoginInternalError("Authentication could not be completed.") from None
