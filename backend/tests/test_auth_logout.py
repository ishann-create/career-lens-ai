"""Logout API tests with isolated clients and an in-memory session double."""

import asyncio
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.api import auth as auth_api
from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.main import app
from app.models import User, UserSession
from app.security import cookies
from app.security import dependencies as auth_dependencies
from app.security.csrf import validate_csrf_token
from app.core import csrf_config
from app.security.dependencies import (
    get_authenticated_db,
    get_logout_db,
)
from app.security.csrf_dependencies import get_csrf_database
from app.security.tokens import generate_session_token, hash_session_token


COOKIE_NAME = "career_lens_session"
TEST_SETTINGS = AuthSettings(_env_file=None, app_env="testing")


class FakeDatabaseError(Exception):
    sqlstate = "08006"


class FakeSession:
    """Track conditional revocation changes until a commit succeeds."""

    def __init__(self):
        self.sessions: dict[bytes, UserSession] = {}
        self.users: dict[object, User] = {}
        self.pending_revocations: list[tuple[bytes, datetime, datetime]] = []
        self.execute_error = None
        self.commit_error = None
        self.commits = 0
        self.rollbacks = 0
        self.execute_count = 0
        self.query_count = 0
        self.db_open_count = 0
        self.setup_error = None

    def execute(self, statement):
        self.execute_count += 1
        if self.execute_error is not None:
            raise self.execute_error
        parameters = statement.compile().params
        token_hash = next(value for value in parameters.values() if isinstance(value, bytes))
        revoked_at = parameters["revoked_at"]
        expires_after = next(
            value
            for key, value in parameters.items()
            if key.startswith("expires_at")
        )
        self.pending_revocations.append((token_hash, revoked_at, expires_after))

    def scalar(self, statement):
        self.query_count += 1
        parameters = statement.compile().params
        token_hash = next(value for value in parameters.values() if isinstance(value, bytes))
        return self.sessions.get(token_hash)

    def commit(self):
        if self.commit_error is not None:
            raise self.commit_error
        for token_hash, revoked_at, expires_after in self.pending_revocations:
            stored = self.sessions.get(token_hash)
            if (
                stored is not None
                and stored.revoked_at is None
                and stored.expires_at > expires_after
            ):
                stored.revoked_at = revoked_at
        self.pending_revocations.clear()
        self.commits += 1

    def rollback(self):
        self.pending_revocations.clear()
        self.rollbacks += 1


@pytest.fixture
def logout_context(monkeypatch):
    session = FakeSession()
    settings = TEST_SETTINGS
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: settings)
    monkeypatch.setattr(
        csrf_config,
        "get_csrf_settings",
        lambda: csrf_config.CsrfSettings(
            secret_key=b"O" * 32,
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=3600,
            trusted_origins=frozenset({"http://localhost:5173"}),
        ),
    )
    previous_current = app.dependency_overrides.get(get_authenticated_db)
    previous_csrf = app.dependency_overrides.get(get_csrf_database)

    def override_auth_db():
        yield session

    def override_logout_db():
        session.db_open_count += 1
        if session.setup_error is not None:
            raise session.setup_error
        yield session

    previous_logout_override = app.dependency_overrides.pop(get_logout_db, None)
    app.dependency_overrides[get_authenticated_db] = override_auth_db
    app.dependency_overrides[get_csrf_database] = override_auth_db
    monkeypatch.setattr(auth_dependencies, "get_db", override_logout_db)
    try:
        yield SimpleNamespace(session=session, settings=settings)
    finally:
        if previous_logout_override is not None:
            app.dependency_overrides[get_logout_db] = previous_logout_override
        if previous_current is None:
            app.dependency_overrides.pop(get_authenticated_db, None)
        else:
            app.dependency_overrides[get_authenticated_db] = previous_current
        if previous_csrf is None:
            app.dependency_overrides.pop(get_csrf_database, None)
        else:
            app.dependency_overrides[get_csrf_database] = previous_csrf


def make_user(email: str = "logout.user@example.com") -> User:
    user = User(
        full_name="Synthetic Logout User",
        email_normalized=email,
        password_hash="synthetic-hash-not-returned",
        is_active=True,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    return user


def add_session(
    fake_session: FakeSession,
    user: User,
    *,
    token: str | None = None,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> tuple[str, UserSession]:
    session_token = token or generate_session_token(settings=TEST_SETTINGS)
    user_session = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(session_token),
        created_at=datetime.now(UTC) - timedelta(days=1),
        expires_at=expires_at or datetime.now(UTC) + timedelta(hours=1),
        revoked_at=revoked_at,
    )
    user_session.user = user
    fake_session.sessions[user_session.token_hash] = user_session
    fake_session.users[user.id] = user
    return session_token, user_session


def request_api(
    method: str,
    path: str,
    *,
    token: str | None = None,
    cookie_name: str = COOKIE_NAME,
    base_url: str = "http://testserver",
    origin: str = "http://localhost:5173",
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url=base_url,
        ) as client:
            if token is not None:
                client.cookies.set(cookie_name, token)
            headers = None
            if method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
                csrf_response = await client.get("/api/v1/auth/csrf")
                assert csrf_response.status_code == 200
                headers = {
                    "Origin": origin,
                    "X-CSRF-Token": csrf_response.json()["csrf_token"],
                }
            return await client.request(method, path, headers=headers)

    return asyncio.run(send_request())


def assert_cookie_deleted(response: httpx.Response, *, name: str = COOKIE_NAME) -> None:
    parsed = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        parsed.load(header)
    deleted = parsed[name]
    assert deleted["max-age"] == "0"
    assert deleted["expires"]
    assert deleted["httponly"]
    assert not deleted["secure"]
    assert deleted["path"] == "/"
    assert deleted["samesite"] == "lax"
    assert "domain=" not in response.headers["set-cookie"].lower()


def test_logout_revokes_only_current_session_and_deletes_cookie(logout_context):
    current_user = make_user()
    current_token, current = add_session(logout_context.session, current_user)
    other_token, other_device = add_session(logout_context.session, current_user)
    other_user = make_user("another.user@example.com")
    other_user_token, other_user_session = add_session(
        logout_context.session,
        other_user,
    )

    response = request_api("POST", "/api/v1/auth/logout", token=current_token)

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert_cookie_deleted(response)
    assert_cookie_deleted(response, name="career_lens_csrf")
    assert current.revoked_at is not None
    assert current.revoked_at.tzinfo is not None
    assert current.revoked_at.utcoffset() == timedelta(0)
    assert other_device.revoked_at is None
    assert other_user_session.revoked_at is None
    assert request_api("GET", "/api/v1/auth/me", token=other_token).status_code == 200
    assert request_api("GET", "/api/v1/auth/me", token=other_user_token).status_code == 200
    assert logout_context.session.commits == 1
    assert logout_context.session.rollbacks == 0
    assert current_token not in response.text
    assert current_token not in str(response.headers)
    assert other_token not in response.text
    assert other_user_token not in response.text
    assert other_user.id in logout_context.session.users


@pytest.mark.parametrize(
    "case_name",
    [
        "missing_cookie",
        "empty_cookie",
        "malformed_cookie",
        "unknown_session",
        "expired_session",
        "already_revoked_session",
    ],
)
def test_logout_is_idempotent_for_missing_or_invalid_sessions(logout_context, case_name):
    token = None
    existing = None
    if case_name == "empty_cookie":
        token = ""
    elif case_name == "malformed_cookie":
        token = "malformed-sensitive-token"
    elif case_name == "unknown_session":
        token = generate_session_token(settings=logout_context.settings)
    elif case_name == "expired_session":
        token, existing = add_session(
            logout_context.session,
            make_user(),
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
    elif case_name == "already_revoked_session":
        previous_revocation = datetime.now(UTC) - timedelta(minutes=5)
        token, existing = add_session(
            logout_context.session,
            make_user(),
            revoked_at=previous_revocation,
        )

    response = request_api("POST", "/api/v1/auth/logout", token=token)

    assert response.status_code == 204
    assert response.content == b""
    assert_cookie_deleted(response)
    assert_cookie_deleted(response, name="career_lens_csrf")
    assert response.headers["cache-control"] == "no-store"
    assert "malformed-sensitive-token" not in response.text
    if token:
        assert token not in response.text
        assert token not in str(response.headers)
    if case_name in {"missing_cookie", "empty_cookie", "malformed_cookie"}:
        assert logout_context.session.execute_count == 0
        assert logout_context.session.commits == 0
        assert logout_context.session.db_open_count == 0
    if case_name == "expired_session":
        assert existing.revoked_at is None
    if case_name == "already_revoked_session":
        assert existing.revoked_at == previous_revocation


def test_repeated_logout_does_not_overwrite_revoked_at(logout_context):
    token, stored = add_session(logout_context.session, make_user())
    first = request_api("POST", "/api/v1/auth/logout", token=token)
    first_revoked_at = stored.revoked_at
    second = request_api("POST", "/api/v1/auth/logout", token=token)

    assert first.status_code == second.status_code == 204
    assert first_revoked_at is not None
    assert stored.revoked_at == first_revoked_at
    assert logout_context.session.commits == 2


def test_logout_cookie_deletion_uses_configured_name_path_and_security_flags(
    monkeypatch,
    logout_context,
):
    secure_settings = AuthSettings(
        _env_file=None,
        app_env="production",
        cookie_secure=True,
        cookie_path="/api/v1/auth",
        session_cookie_name="custom_session_cookie",
    )
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: secure_settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: secure_settings)
    monkeypatch.setattr(
        csrf_config,
        "get_csrf_settings",
        lambda: csrf_config.CsrfSettings(
            secret_key=b"O" * 32,
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=3600,
            trusted_origins=frozenset(
                {"http://localhost:5173", "https://localhost:5173"}
            ),
        ),
    )
    response = request_api(
        "POST",
        "/api/v1/auth/logout",
        cookie_name=secure_settings.session_cookie_name,
        base_url="https://testserver",
        origin="https://localhost:5173",
    )

    assert response.status_code == 204
    parsed = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        parsed.load(header)
    deleted = parsed[secure_settings.session_cookie_name]
    assert deleted["max-age"] == "0"
    assert deleted["path"] == "/api/v1/auth"
    assert deleted["httponly"]
    assert deleted["secure"]
    assert deleted["samesite"] == "lax"


def test_database_update_failure_rolls_back_and_returns_sanitized_503(logout_context):
    token, stored = add_session(logout_context.session, make_user())
    logout_context.session.execute_error = OperationalError(
        "UPDATE user_sessions",
        {},
        FakeDatabaseError(),
    )

    response = request_api("POST", "/api/v1/auth/logout", token=token)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Authentication is temporarily unavailable."
    }
    assert logout_context.session.rollbacks == 1
    assert stored.revoked_at is None
    assert "set-cookie" not in response.headers
    assert token not in response.text
    assert token not in str(response.headers)
    assert "08006" not in response.text


def test_valid_cookie_database_setup_failure_returns_503(logout_context):
    from app.core.config import DatabaseConfigurationError

    logout_context.session.setup_error = DatabaseConfigurationError(
        "synthetic database setup details"
    )
    token = generate_session_token(settings=logout_context.settings)

    response = request_api("POST", "/api/v1/auth/logout", token=token)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Authentication is temporarily unavailable."
    }
    assert "set-cookie" not in response.headers
    assert "synthetic database setup details" not in response.text


def test_missing_cookie_clears_without_database_availability(logout_context):
    from app.core.config import DatabaseConfigurationError

    logout_context.session.setup_error = DatabaseConfigurationError(
        "synthetic database setup details"
    )
    response = request_api("POST", "/api/v1/auth/logout")

    assert response.status_code == 204
    assert response.content == b""
    assert_cookie_deleted(response)
    assert_cookie_deleted(response, name="career_lens_csrf")
    assert logout_context.session.db_open_count == 0


def test_failed_commit_does_not_report_success_or_clear_cookie(logout_context):
    token, stored = add_session(logout_context.session, make_user())
    logout_context.session.commit_error = OperationalError(
        "COMMIT",
        {},
        FakeDatabaseError(),
    )

    response = request_api("POST", "/api/v1/auth/logout", token=token)

    assert response.status_code == 503
    assert logout_context.session.rollbacks == 1
    assert stored.revoked_at is None
    assert "set-cookie" not in response.headers
    assert token not in response.text


def test_revoked_session_is_rejected_by_current_user_endpoint(logout_context):
    token, stored = add_session(logout_context.session, make_user())
    logout_response = request_api("POST", "/api/v1/auth/logout", token=token)
    current_user_response = request_api("GET", "/api/v1/auth/me", token=token)

    assert logout_response.status_code == 204
    assert stored.revoked_at is not None
    assert current_user_response.status_code == 401
    assert current_user_response.json() == {"detail": "Authentication required."}


def test_logout_clears_csrf_cookie_and_invalidates_session_bound_token(logout_context):
    token, stored = add_session(logout_context.session, make_user())
    csrf_settings = csrf_config.get_csrf_settings()

    async def send_logout():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            client.cookies.set(COOKIE_NAME, token)
            csrf_response = await client.get("/api/v1/auth/csrf")
            csrf_token = csrf_response.json()["csrf_token"]
            response = await client.post(
                "/api/v1/auth/logout",
                headers={
                    "Origin": "http://localhost:5173",
                    "X-CSRF-Token": csrf_token,
                },
            )
            return csrf_token, response, await client.get("/api/v1/auth/me")

    old_csrf_token, response, current_user_response = asyncio.run(send_logout())

    assert response.status_code == 204
    assert_cookie_deleted(response, name="career_lens_csrf")
    assert stored.revoked_at is not None
    assert current_user_response.status_code == 401
    assert not validate_csrf_token(old_csrf_token, settings=csrf_settings)


def test_get_logout_is_not_allowed(logout_context):
    response = request_api("GET", "/api/v1/auth/logout")
    assert response.status_code == 405
    assert response.headers["cache-control"] == "no-store"
