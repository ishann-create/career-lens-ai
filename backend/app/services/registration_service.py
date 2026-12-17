"""Business logic for creating user accounts safely."""

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.auth_config import (
    AuthConfigurationError,
    AuthSettings,
    get_auth_settings,
)
from app.repositories.users import add_user, find_user_by_normalized_email
from app.schemas.auth import RegisteredUserResponse
from app.security.passwords import (
    PasswordPolicyError,
    PasswordSecurityError,
    hash_password,
    validate_password_policy,
)


EMAIL_UNIQUE_CONSTRAINT = "uq_users_email_normalized"


class RegistrationInputError(ValueError):
    """Raised when registration business data is invalid."""


class DuplicateEmailError(ValueError):
    """Raised when an account already uses the normalized email."""


class RegistrationDatabaseUnavailable(RuntimeError):
    """Raised when the database cannot complete a registration operation."""


class RegistrationInternalError(RuntimeError):
    """Raised for unexpected failures without exposing internal details."""


def normalize_email_address(email: str) -> str:
    """Validate and lowercase email without a DNS or mailbox lookup."""
    try:
        result = validate_email(email.strip(), check_deliverability=False)
    except (EmailNotValidError, AttributeError):
        raise RegistrationInputError("Enter a valid email address.") from None

    normalized = result.normalized.lower()
    if len(normalized) > 320:
        raise RegistrationInputError("Email address is too long.")
    return normalized


def _rollback(session: Session) -> None:
    """Roll back the current unit of work without leaking driver errors."""
    try:
        session.rollback()
    except DBAPIError:
        raise RegistrationDatabaseUnavailable(
            "Registration could not be completed. Please try again."
        ) from None
    except SQLAlchemyError:
        raise RegistrationInternalError(
            "Registration could not be completed."
        ) from None
    except Exception:
        raise RegistrationInternalError(
            "Registration could not be completed."
        ) from None


def _is_email_unique_violation(error: IntegrityError) -> bool:
    """Match only PostgreSQL's named normalized-email unique constraint."""
    original = error.orig
    diagnostic = getattr(original, "diag", None)
    return (
        getattr(original, "sqlstate", None) == "23505"
        and getattr(diagnostic, "constraint_name", None) == EMAIL_UNIQUE_CONSTRAINT
    )


def register_user(
    session: Session,
    *,
    full_name: str,
    email: str,
    password: str,
    settings: AuthSettings | None = None,
) -> RegisteredUserResponse:
    """Validate, hash, and commit a user, returning only public account fields."""
    name = full_name.strip() if isinstance(full_name, str) else ""
    if not name:
        raise RegistrationInputError("Full name is required.")
    if len(name) > 150:
        raise RegistrationInputError("Full name is too long.")

    normalized_email = normalize_email_address(email)
    try:
        configured = settings or get_auth_settings()
    except AuthConfigurationError:
        raise RegistrationInternalError("Registration could not be completed.") from None
    try:
        validate_password_policy(password, settings=configured)
    except PasswordPolicyError as error:
        raise RegistrationInputError(str(error)) from None

    try:
        if find_user_by_normalized_email(session, normalized_email) is not None:
            raise DuplicateEmailError("An account with this email already exists.")

        password_hash = hash_password(password, settings=configured)
        user = add_user(
            session,
            full_name=name,
            normalized_email=normalized_email,
            password_hash=password_hash,
        )
        public_user = RegisteredUserResponse(
            id=user.id,
            full_name=user.full_name,
            email=user.email_normalized,
            created_at=user.created_at,
        )
        session.commit()
        return public_user
    except DuplicateEmailError:
        _rollback(session)
        raise
    except IntegrityError as error:
        _rollback(session)
        if _is_email_unique_violation(error):
            raise DuplicateEmailError(
                "An account with this email already exists."
            ) from None
        raise RegistrationInternalError("Registration could not be completed.") from None
    except DBAPIError:
        _rollback(session)
        raise RegistrationDatabaseUnavailable(
            "Registration could not be completed. Please try again."
        ) from None
    except PasswordSecurityError:
        _rollback(session)
        raise RegistrationInternalError("Registration could not be completed.") from None
    except SQLAlchemyError:
        _rollback(session)
        raise RegistrationInternalError("Registration could not be completed.") from None
    except Exception:
        _rollback(session)
        raise RegistrationInternalError("Registration could not be completed.") from None
