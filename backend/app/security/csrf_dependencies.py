"""FastAPI dependencies for session-aware CSRF validation."""

from collections.abc import Generator
import hmac

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core import csrf_config
from app.core.auth_config import AuthConfigurationError
from app.core.config import DatabaseConfigurationError
from app.core.csrf_config import CsrfConfigurationError, CsrfSettings
from app.db.session import get_db
from app.models import User
from app.security.cookies import read_session_cookie
from app.security.csrf import is_trusted_request_origin, validate_csrf_token
from app.security.dependencies import authenticate_session_token, get_current_user


_CSRF_REJECTED = "CSRF validation failed."


def _csrf_forbidden() -> HTTPException:
    """Return one generic rejection for every CSRF validation failure."""
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=_CSRF_REJECTED,
    )


def _configuration_failed() -> HTTPException:
    """Return a safe response when required CSRF configuration is unavailable."""
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="CSRF protection could not be initialized.",
    )


def get_csrf_database(request: Request) -> Generator[Session | None, None, None]:
    """Open a DB session only when a syntactically valid auth cookie exists."""
    try:
        session_token = read_session_cookie(request)
    except AuthConfigurationError:
        raise _configuration_failed() from None
    if session_token is None:
        yield None
        return
    try:
        yield from get_db()
    except (DatabaseConfigurationError, SQLAlchemyError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None


def get_csrf_session_token(
    request: Request,
    session: Session | None = Depends(get_csrf_database),
) -> str | None:
    """Return the active session token internally, or anonymous context."""
    try:
        token = read_session_cookie(request)
    except AuthConfigurationError:
        raise _configuration_failed() from None
    if token is None or session is None:
        return None
    try:
        authenticate_session_token(session, token)
    except HTTPException as error:
        if error.status_code == status.HTTP_401_UNAUTHORIZED:
            return None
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
    return token


def require_csrf(
    request: Request,
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
    session_token: str | None = Depends(get_csrf_session_token),
) -> None:
    """Validate origin, double-submit equality, signature, expiry, and binding."""
    try:
        settings: CsrfSettings = csrf_config.get_csrf_settings()
    except CsrfConfigurationError:
        raise _configuration_failed() from None

    if not is_trusted_request_origin(request, settings):
        raise _csrf_forbidden()

    cookie_token = request.cookies.get(settings.cookie_name)
    header_token = request.headers.get(settings.header_name)
    if settings.header_name.lower() == "x-csrf-token" and csrf_header is not None:
        header_token = csrf_header

    if (
        not cookie_token
        or not header_token
        or len(cookie_token) > 512
        or len(header_token) > 512
    ):
        raise _csrf_forbidden()
    if not hmac.compare_digest(cookie_token, header_token):
        raise _csrf_forbidden()
    if not validate_csrf_token(
        cookie_token,
        session_token=session_token,
        settings=settings,
    ):
        raise _csrf_forbidden()


def require_authenticated_csrf(
    user: User = Depends(get_current_user),
    _csrf_validated: None = Depends(require_csrf),
) -> User:
    """Require an active session before validating its session-bound CSRF token."""
    return user
