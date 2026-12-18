"""Reusable FastAPI dependencies for the configured rate-limit policies."""

from collections.abc import Callable
from functools import lru_cache

from fastapi import Depends, HTTPException, Request, status

from app.core.rate_limit_config import (
    RateLimitConfigurationError,
    RateLimitSettings,
    get_rate_limit_settings,
)
from app.models import User
from app.security.dependencies import get_current_user
from app.security.rate_limiter import (
    InMemoryRateLimiter,
    RateLimitStore,
    make_rate_limit_key,
    normalize_client_ip,
)


_TOO_MANY_REQUESTS = "Too many requests. Please try again later."


@lru_cache(maxsize=1)
def get_rate_limiter() -> RateLimitStore:
    """Provide the process-local store as an overridable FastAPI dependency."""
    try:
        settings = get_rate_limit_settings()
    except RateLimitConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Request protection could not be initialized.",
        ) from None
    return InMemoryRateLimiter(max_identities=settings.max_identities)


def _limit_identity(
    limiter: RateLimitStore,
    *,
    scope: str,
    identity: str,
    limit: int,
    window_seconds: int,
    settings: RateLimitSettings,
) -> None:
    key = make_rate_limit_key(scope, identity, settings.hash_key)
    decision = limiter.consume(key, limit=limit, window_seconds=window_seconds)
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=_TOO_MANY_REQUESTS,
            headers={
                "Retry-After": str(max(1, decision.retry_after)),
                "Cache-Control": "no-store",
            },
        )


def rate_limit_ip(policy_name: str) -> Callable[..., None]:
    """Build an endpoint dependency using the request's actual socket peer."""
    def enforce(
        request: Request,
        limiter: RateLimitStore = Depends(get_rate_limiter),
    ) -> None:
        try:
            settings = get_rate_limit_settings()
        except RateLimitConfigurationError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Request protection could not be initialized.",
            ) from None
        limit = getattr(settings, f"{policy_name}_max")
        window_seconds = getattr(settings, f"{policy_name}_window")
        host = request.client.host if request.client is not None else None
        identity = normalize_client_ip(host)
        _limit_identity(
            limiter,
            scope=policy_name,
            identity=identity,
            limit=limit,
            window_seconds=window_seconds,
            settings=settings,
        )

    enforce.__name__ = f"enforce_{policy_name}_rate_limit"
    return enforce


def rate_limit_authenticated_user(policy_name: str) -> Callable[..., None]:
    """Apply an account-scoped budget using the matching existing policy."""
    def enforce(
        user: User = Depends(get_current_user),
        limiter: RateLimitStore = Depends(get_rate_limiter),
    ) -> None:
        try:
            settings = get_rate_limit_settings()
        except RateLimitConfigurationError:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Request protection could not be initialized.",
            ) from None
        limit = getattr(settings, f"{policy_name}_max")
        window_seconds = getattr(settings, f"{policy_name}_window")
        _limit_identity(
            limiter,
            scope=f"{policy_name}_user",
            identity=str(user.id),
            limit=limit,
            window_seconds=window_seconds,
            settings=settings,
        )

    enforce.__name__ = f"enforce_{policy_name}_user_rate_limit"
    return enforce


def consume_login_account_attempt(email: str, limiter: RateLimitStore) -> str:
    """Consume one normalized account attempt without storing the raw email."""
    from app.services.registration_service import normalize_email_address

    try:
        settings = get_rate_limit_settings()
    except RateLimitConfigurationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Request protection could not be initialized.",
        ) from None
    normalized_email = normalize_email_address(email)
    key = make_rate_limit_key("login_account", normalized_email, settings.hash_key)
    decision = limiter.consume(
        key,
        limit=settings.login_account_max,
        window_seconds=settings.login_account_window,
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=_TOO_MANY_REQUESTS,
            headers={
                "Retry-After": str(max(1, decision.retry_after)),
                "Cache-Control": "no-store",
            },
        )
    return key


def reset_login_account_attempt(key: str, limiter: RateLimitStore) -> None:
    """Reset failed-attempt history after a successful login."""
    limiter.reset(key)
