"""Shared test fixtures for isolated process-local rate-limit state."""

import pytest

from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.main import app
from app.core.rate_limit_config import RateLimitSettings
from app.security.rate_limit_dependencies import get_rate_limiter
from app.security.rate_limiter import InMemoryRateLimiter


_NO_OVERRIDE = object()


@pytest.fixture
def synthetic_rate_limit_settings():
    """Provide deterministic policies without reading real dotenv values."""
    return RateLimitSettings(
        hash_key=b"T" * 32,
        max_identities=10_000,
        login_ip_max=10,
        login_ip_window=60,
        login_account_max=5,
        login_account_window=300,
        registration_ip_max=3,
        registration_ip_window=600,
        csrf_ip_max=60,
        csrf_ip_window=60,
        resume_ip_max=10,
        resume_ip_window=60,
        recommendation_ip_max=5,
        recommendation_ip_window=60,
        interview_ip_max=5,
        interview_ip_window=60,
    )


@pytest.fixture
def synthetic_csrf_environment(monkeypatch):
    """Use test-only CSRF and cookie settings without reading real .env files."""
    csrf_settings = CsrfSettings(
        secret_key=b"C" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({"http://localhost:5173"}),
    )
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: csrf_settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr("app.security.cookies.get_auth_settings", lambda: auth_settings)
    return csrf_settings


@pytest.fixture(autouse=True)
def isolated_rate_limit_store():
    """Give each test its own store so API limits cannot leak across tests."""
    previous = app.dependency_overrides.get(get_rate_limiter, _NO_OVERRIDE)
    limiter = InMemoryRateLimiter()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    try:
        yield limiter
    finally:
        if previous is _NO_OVERRIDE:
            app.dependency_overrides.pop(get_rate_limiter, None)
        else:
            app.dependency_overrides[get_rate_limiter] = previous
