"""Business logic for revoking one browser session safely."""

from datetime import UTC, datetime

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.sessions import revoke_unexpired_session
from app.security.tokens import hash_session_token


class LogoutDatabaseUnavailable(RuntimeError):
    """Raised when a logout database transaction cannot be completed."""


class LogoutInternalError(RuntimeError):
    """Raised when logout fails for an unexpected internal reason."""


def revoke_current_session(session: Session, token: str) -> None:
    """Commit a conditional revocation for the token supplied by the cookie."""
    try:
        token_hash = hash_session_token(token)
        revoked_at = datetime.now(UTC)
        revoke_unexpired_session(
            session,
            token_hash=token_hash,
            revoked_at=revoked_at,
        )
        session.commit()
    except SQLAlchemyError:
        _rollback(session)
        raise LogoutDatabaseUnavailable(
            "Authentication is temporarily unavailable."
        ) from None
    except Exception:
        _rollback(session)
        raise LogoutInternalError("Logout could not be completed.") from None


def _rollback(session: Session) -> None:
    """Best-effort rollback without allowing driver details to escape."""
    try:
        session.rollback()
    except Exception:
        pass
