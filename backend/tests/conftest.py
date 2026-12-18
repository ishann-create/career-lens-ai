"""Shared test fixtures for isolated process-local rate-limit state."""

import pytest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.main import app
from app.models import User, UserSession
from app.core.rate_limit_config import RateLimitSettings
from app.security.rate_limit_dependencies import get_rate_limiter
from app.security.rate_limiter import InMemoryRateLimiter
from app.security.csrf import generate_csrf_token
from app.security.dependencies import get_authenticated_db
from app.security.csrf_dependencies import get_csrf_database
from app.security.tokens import generate_session_token, hash_session_token
from workspace_auth import reset_workspace_credentials, set_workspace_credentials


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


@pytest.fixture
def authenticated_workspace(monkeypatch, synthetic_rate_limit_settings):
    """Give business-logic API tests one synthetic signed-in user.

    Access-control tests deliberately do not request this fixture and exercise
    the real session and CSRF dependencies instead.
    """
    from app.security import cookies, rate_limit_dependencies

    user = User(
        full_name="Synthetic Workspace User",
        email_normalized="workspace-test@example.com",
        password_hash="synthetic-test-hash",
        is_active=True,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    csrf_settings = CsrfSettings(
        secret_key=b"W" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({"http://localhost:5173"}),
    )
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: csrf_settings)
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(
        "app.security.csrf.get_auth_settings", lambda: auth_settings
    )
    token = generate_session_token(settings=auth_settings)
    session_record = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    session_record.user = user

    class WorkspaceSession:
        def scalar(self, statement):
            digest = next(
                value for value in statement.compile().params.values()
                if isinstance(value, bytes)
            )
            return session_record if digest == session_record.token_hash else None

    session = WorkspaceSession()
    csrf_token = generate_csrf_token(session_token=token, settings=csrf_settings)
    credentials_token = set_workspace_credentials({
        "cookies": {
            auth_settings.session_cookie_name: token,
            csrf_settings.cookie_name: csrf_token,
        },
        "cookie_path": auth_settings.cookie_path,
        "headers": {
            "Origin": "http://localhost:5173",
            csrf_settings.header_name: csrf_token,
        },
    })
    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )

    targets = (get_authenticated_db, get_csrf_database)
    previous = {target: app.dependency_overrides.get(target) for target in targets}

    def override_db():
        yield session

    app.dependency_overrides[get_authenticated_db] = override_db
    app.dependency_overrides[get_csrf_database] = override_db
    try:
        yield user
    finally:
        for target, override in previous.items():
            if override is None:
                app.dependency_overrides.pop(target, None)
            else:
                app.dependency_overrides[target] = override
        reset_workspace_credentials(credentials_token)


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
