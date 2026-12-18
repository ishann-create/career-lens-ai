"""Public account registration and login endpoints."""

from collections.abc import Generator

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core import csrf_config
from app.core.auth_config import AuthConfigurationError
from app.core.csrf_config import CsrfConfigurationError
from app.core.config import DatabaseConfigurationError
from app.db.session import get_db
from app.schemas.auth import (
    CsrfTokenResponse,
    LoginRequest,
    RegisteredUserResponse,
    RegistrationRequest,
)
from app.models import User
from app.security.cookies import (
    clear_session_cookie,
    read_session_cookie,
    set_session_cookie,
)
from app.security.csrf import (
    clear_csrf_cookie,
    generate_csrf_token,
    set_csrf_cookie,
)
from app.security.csrf_dependencies import get_csrf_session_token, require_csrf
from app.security.dependencies import get_current_user, get_logout_db
from app.security.rate_limit_dependencies import (
    consume_login_account_attempt,
    rate_limit_ip,
    reset_login_account_attempt,
    get_rate_limiter,
)
from app.security.rate_limiter import RateLimitStore
from app.services.login_service import (
    InvalidCredentialsError,
    LoginDatabaseUnavailable,
    LoginInternalError,
    login_user,
)
from app.services.logout_service import (
    LogoutDatabaseUnavailable,
    LogoutInternalError,
    revoke_current_session,
)
from app.services.registration_service import (
    DuplicateEmailError,
    RegistrationDatabaseUnavailable,
    RegistrationInputError,
    RegistrationInternalError,
    register_user,
)
from app.services.registration_diagnostics import log_registration_failure


router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


def get_registration_db() -> Generator[Session, None, None]:
    """Reuse the standard session dependency and sanitize setup failures."""
    try:
        yield from get_db()
    except (DatabaseConfigurationError, DBAPIError) as error:
        log_registration_failure("database_session_dependency", error)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration is temporarily unavailable.",
        ) from None


def get_login_db() -> Generator[Session, None, None]:
    """Reuse the standard session dependency and sanitize setup failures."""
    try:
        yield from get_db()
    except (DatabaseConfigurationError, DBAPIError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None


@router.get(
    "/csrf",
    dependencies=[Depends(rate_limit_ip("csrf_ip"))],
    response_model=CsrfTokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a CSRF token",
    description=(
        "Issue an anonymous token for registration/login or a token bound to "
        "the current authenticated session."
    ),
    responses={
        503: {"description": "Authentication state could not be checked."},
        500: {"description": "CSRF protection could not be initialized."},
    },
)
def get_csrf(
    response: Response,
    session_token: str | None = Depends(get_csrf_session_token),
) -> CsrfTokenResponse:
    """Issue a signed CSRF token and matching HttpOnly cookie."""
    try:
        settings = csrf_config.get_csrf_settings()
        token = generate_csrf_token(session_token=session_token, settings=settings)
        set_csrf_cookie(response, token, settings=settings)
    except (AuthConfigurationError, CsrfConfigurationError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="CSRF protection could not be initialized.",
        ) from None
    return CsrfTokenResponse(csrf_token=token)


@router.post(
    "/register",
    dependencies=[
        Depends(require_csrf),
        Depends(rate_limit_ip("registration_ip")),
    ],
    response_model=RegisteredUserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a user account",
    description=(
        "Create an account with a name, email address, and password. "
        "Registration does not sign the user in or issue a session cookie."
    ),
    responses={
        409: {"description": "An account with this email already exists."},
        422: {"description": "The registration details are invalid."},
        503: {"description": "The account database is unavailable."},
        500: {"description": "The account could not be created."},
    },
)
def register(
    request: RegistrationRequest,
    session: Session = Depends(get_registration_db),
) -> RegisteredUserResponse:
    """Create a user without creating an authenticated session."""
    try:
        return register_user(
            session,
            full_name=request.full_name,
            email=str(request.email),
            password=request.password.get_secret_value(),
        )
    except RegistrationInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    except DuplicateEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from None
    except RegistrationDatabaseUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Registration is temporarily unavailable.",
        ) from None
    except RegistrationInternalError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration could not be completed.",
        ) from None


@router.post(
    "/login",
    dependencies=[Depends(require_csrf), Depends(rate_limit_ip("login_ip"))],
    response_model=RegisteredUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Sign in to a user account",
    description=(
        "Verify an account password and create a server-side session. "
        "The opaque session token is delivered only in an HttpOnly cookie."
    ),
    responses={
        401: {"description": "The email or password is incorrect."},
        422: {"description": "The login details are invalid."},
        503: {"description": "The account database is unavailable."},
        500: {"description": "Authentication could not be completed."},
    },
)
def login(
    request: LoginRequest,
    response: Response,
    session: Session = Depends(get_login_db),
    limiter: RateLimitStore = Depends(get_rate_limiter),
) -> RegisteredUserResponse:
    """Verify account credentials and issue a cookie after commit."""
    account_key = consume_login_account_attempt(str(request.email), limiter)
    try:
        result = login_user(
            session,
            email=str(request.email),
            password=request.password.get_secret_value(),
        )
        # login_user returns only after its transaction has committed.
        set_session_cookie(response, result.session_token, result.expires_at)
        reset_login_account_attempt(account_key, limiter)
        return result.user
    except RegistrationInputError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from None
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Session"},
        ) from None
    except LoginDatabaseUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication is temporarily unavailable.",
        ) from None
    except LoginInternalError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None
    except (ValueError, DatabaseConfigurationError):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None


@router.get(
    "/me",
    response_model=RegisteredUserResponse,
    status_code=status.HTTP_200_OK,
    summary="Get the authenticated user",
    description=(
        "Validate the configured session cookie and return the public profile "
        "of its active user."
    ),
    responses={
        401: {"description": "A valid authenticated session is required."},
        503: {"description": "The account database is unavailable."},
        500: {"description": "Authentication could not be completed."},
    },
)
def get_me(user: User = Depends(get_current_user)) -> RegisteredUserResponse:
    """Return only public profile fields for the authenticated user."""
    return RegisteredUserResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email_normalized,
        created_at=user.created_at,
    )


@router.post(
    "/logout",
    dependencies=[Depends(require_csrf)],
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
    summary="Sign out of the current session",
    description=(
        "Revoke only the session identified by the configured cookie, then "
        "delete that cookie in the browser."
    ),
    responses={
        204: {"description": "The current session was cleared."},
        503: {"description": "The session database is unavailable."},
        500: {"description": "Logout could not be completed."},
    },
)
def logout(
    request: Request,
    session: Session | None = Depends(get_logout_db),
) -> Response:
    """Idempotently revoke the cookie's session and clear the cookie."""
    try:
        token = read_session_cookie(request)
    except AuthConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Authentication could not be completed.",
        ) from None

    if token is not None:
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Logout could not be completed.",
            )
        try:
            revoke_current_session(session, token)
        except LogoutDatabaseUnavailable:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication is temporarily unavailable.",
            ) from None
        except LogoutInternalError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Logout could not be completed.",
            ) from None

    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    clear_csrf_cookie(response)
    return response
