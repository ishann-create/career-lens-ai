"""Safe, development-only diagnostics for account registration failures."""

import logging
import re
from uuid import uuid4

from app.core.auth_config import AuthConfigurationError, get_auth_settings


logger = logging.getLogger(__name__)
_SQLSTATE_PATTERN = re.compile(r"^[0-9A-Z]{5}$")


def _sqlstate(error: BaseException) -> str | None:
    """Return a validated database SQLSTATE without exposing driver details."""
    original = getattr(error, "orig", None)
    candidate = getattr(original, "sqlstate", None)
    if not isinstance(candidate, str) or not _SQLSTATE_PATTERN.fullmatch(candidate):
        candidate = getattr(error, "sqlstate", None)
    return (
        candidate
        if isinstance(candidate, str) and _SQLSTATE_PATTERN.fullmatch(candidate)
        else None
    )


def log_registration_failure(
    stage: str,
    error: BaseException,
    *,
    app_env: str | None = None,
) -> str | None:
    """Log only safe failure metadata outside production, returning its ID."""
    if app_env is None:
        try:
            app_env = get_auth_settings().app_env
        except AuthConfigurationError:
            return None

    if app_env not in {"development", "testing", "local"}:
        return None

    diagnostic_id = uuid4().hex[:12]
    logger.error(
        "Registration failure diagnostic_id=%s stage=%s exception_class=%s sqlstate=%s",
        diagnostic_id,
        stage,
        type(error).__name__,
        _sqlstate(error) or "unavailable",
    )
    return diagnostic_id
