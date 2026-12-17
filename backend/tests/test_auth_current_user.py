"""Current-user API tests using synthetic users and sessions."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError

from app.core.auth_config import AuthSettings
from app.main import app
from app.models import User, UserSession
from app.security import cookies
from app.security.dependencies import (
    authenticate_session_token,
    get_authenticated_db,
)
from app.security.tokens import generate_session_token, hash_session_token


COOKIE_NAME = "career_lens_session"


class FakeDatabaseError(Exception):
    sqlstate = "08006"


class FakeSession:
    """Implement read-only session lookup plus counters for forbidden writes."""

    def __init__(self):
        self.sessions: dict[bytes, UserSession] = {}
        self.query_count = 0
        self.commits = 0
        self.added: list[object] = []
        self.rollbacks = 0
        self.lookup_error = None

    def scalar(self, statement):
        self.query_count += 1
        if self.lookup_error is not None:
            raise self.lookup_error
        token_hash = next(
            value
            for value in statement.compile().params.values()
            if isinstance(value, bytes)
        )
        return self.sessions.get(token_hash)

    def rollback(self):
        self.rollbacks += 1

    def commit(self):
        self.commits += 1

    def add(self, instance):
        self.added.append(instance)


@pytest.fixture
def auth_context(monkeypatch):
    session = FakeSession()
    settings = AuthSettings(_env_file=None, app_env="testing")
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: settings)
    previous = app.dependency_overrides.get(get_authenticated_db)

    def override_auth_db():
        yield session

    app.dependency_overrides[get_authenticated_db] = override_auth_db
    try:
        yield SimpleNamespace(session=session, settings=settings)
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_authenticated_db, None)
        else:
            app.dependency_overrides[get_authenticated_db] = previous


def make_user(*, active: bool = True) -> User:
    user = User(
        full_name="Synthetic User",
        email_normalized="synthetic.user@example.com",
        password_hash="not-used-by-current-user-test",
        is_active=active,
    )
    user.id = uuid4()
    user.created_at = datetime(2026, 12, 17, 10, 30, tzinfo=UTC)
    return user


def add_session(
    fake_session: FakeSession,
    token: str,
    *,
    user: User | None = None,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> UserSession:
    user_session = UserSession(
        user_id=user.id if user else uuid4(),
        token_hash=hash_session_token(token),
        expires_at=expires_at or datetime.now(UTC) + timedelta(hours=1),
        revoked_at=revoked_at,
    )
    user_session.user = user
    fake_session.sessions[user_session.token_hash] = user_session
    return user_session


def get_me(
    *,
    token: str | None = None,
    cookie_name: str = COOKIE_NAME,
    params: dict | None = None,
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            if token is not None:
                client.cookies.set(cookie_name, token)
            return await client.get(
                "/api/v1/auth/me",
                params=params,
            )

    return asyncio.run(send_request())


def test_valid_session_returns_only_public_user_fields(auth_context):
    token = generate_session_token(settings=auth_context.settings)
    user = make_user()
    stored = add_session(auth_context.session, token, user=user)

    response = get_me(token=token)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "id": str(user.id),
        "full_name": user.full_name,
        "email": user.email_normalized,
        "created_at": "2026-12-17T10:30:00Z",
    }
    assert "set-cookie" not in response.headers
    for secret in (
        token,
        stored.token_hash.hex(),
        "not-used-by-current-user-test",
        "password_hash",
        "token_hash",
    ):
        assert secret not in response.text
    assert auth_context.session.commits == 0
    assert auth_context.session.added == []
    assert auth_context.session.sessions[stored.token_hash] is stored


@pytest.mark.parametrize(
    "failure_case",
    [
        "missing_cookie",
        "empty_cookie",
        "malformed_token",
        "unknown_session",
        "expired_session",
        "revoked_session",
        "inactive_user",
        "missing_user",
    ],
)
def test_all_invalid_sessions_use_the_same_unauthorized_response(
    auth_context,
    failure_case,
):
    token = generate_session_token(settings=auth_context.settings)
    provided_token = token
    if failure_case == "missing_cookie":
        provided_token = None
    elif failure_case == "empty_cookie":
        provided_token = ""
    elif failure_case == "malformed_token":
        provided_token = "malformed-sensitive-token-value"
    elif failure_case == "expired_session":
        add_session(
            auth_context.session,
            token,
            user=make_user(),
            expires_at=datetime.now(UTC) - timedelta(seconds=1),
        )
    elif failure_case == "revoked_session":
        add_session(
            auth_context.session,
            token,
            user=make_user(),
            revoked_at=datetime.now(UTC),
        )
    elif failure_case == "inactive_user":
        add_session(auth_context.session, token, user=make_user(active=False))
    elif failure_case == "missing_user":
        add_session(auth_context.session, token, user=None)

    response = get_me(token=provided_token)

    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert token not in response.text
    assert "malformed-sensitive-token-value" not in response.text
    assert auth_context.session.commits == 0
    assert auth_context.session.added == []


def test_session_expiring_exactly_now_is_rejected(auth_context):
    token = generate_session_token(settings=auth_context.settings)
    expiration = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    add_session(
        auth_context.session,
        token,
        user=make_user(),
        expires_at=expiration,
    )

    with pytest.raises(HTTPException) as error:
        authenticate_session_token(auth_context.session, token, now=expiration)

    assert error.value.status_code == 401
    assert error.value.detail == "Authentication required."


def test_configured_cookie_name_is_used(monkeypatch, auth_context):
    custom_settings = AuthSettings(
        _env_file=None,
        app_env="testing",
        session_cookie_name="custom_career_session",
    )
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: custom_settings)
    token = generate_session_token(settings=custom_settings)
    add_session(auth_context.session, token, user=make_user())

    response = get_me(token=token, cookie_name="custom_career_session")

    assert response.status_code == 200


def test_query_parameter_token_is_ignored(auth_context):
    token = generate_session_token(settings=auth_context.settings)
    add_session(auth_context.session, token, user=make_user())

    response = get_me(params={"token": token})

    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert auth_context.session.query_count == 0
    assert auth_context.session.commits == 0
    assert auth_context.session.added == []


def test_database_failure_is_sanitized_and_rolled_back(auth_context):
    auth_context.session.lookup_error = OperationalError(
        "SELECT user_sessions",
        {},
        FakeDatabaseError(),
    )
    token = generate_session_token(settings=auth_context.settings)

    response = get_me(token=token)

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Authentication is temporarily unavailable."
    }
    assert response.headers["cache-control"] == "no-store"
    assert auth_context.session.rollbacks == 1
    assert "synthetic" not in response.text
    assert token not in response.text
