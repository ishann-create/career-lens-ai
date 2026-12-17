"""Login API tests using synthetic users and an isolated session double."""

import asyncio
import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from argon2 import PasswordHasher
from argon2.low_level import Type
from sqlalchemy.exc import OperationalError

from app.api import auth as auth_api
from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.main import app
from app.models import User, UserSession
from app.security.tokens import hash_session_token
from app.services import login_service


PASSWORD = "  Synthetic login password with spaces!  "
EMAIL = "login.user@example.com"
_TEST_HASHER = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1, type=Type.ID)


class FakeDatabaseError(Exception):
    sqlstate = "08006"


class FakeSession:
    """Implement the limited Session API called by the login service."""

    def __init__(self):
        self.users: dict[str, User] = {}
        self.sessions: list[UserSession] = []
        self.pending: list[object] = []
        self.commits = 0
        self.rollbacks = 0
        self.lookup_error = None
        self.commit_error = None

    def scalar(self, statement):
        if self.lookup_error:
            raise self.lookup_error
        normalized_email = next(iter(statement.compile().params.values()))
        return self.users.get(normalized_email)

    def add(self, instance):
        self.pending.append(instance)

    def flush(self):
        for instance in self.pending:
            instance.id = getattr(instance, "id", None) or uuid4()
            if isinstance(instance, UserSession):
                instance.created_at = datetime.now(UTC)

    def commit(self):
        if self.commit_error:
            raise self.commit_error
        self.sessions.extend(item for item in self.pending if isinstance(item, UserSession))
        self.pending.clear()
        self.commits += 1

    def rollback(self):
        self.pending.clear()
        self.rollbacks += 1


@pytest.fixture
def login_context(monkeypatch):
    session = FakeSession()
    settings = AuthSettings(
        _env_file=None,
        app_env="testing",
        session_expire_minutes=30,
    )
    monkeypatch.setattr(
        csrf_config,
        "get_csrf_settings",
        lambda: csrf_config.CsrfSettings(
            secret_key=b"L" * 32,
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=3600,
            trusted_origins=frozenset({"http://localhost:5173"}),
        ),
    )
    dummy_hash = _TEST_HASHER.hash("synthetic dummy password")
    monkeypatch.setattr(login_service, "_dummy_hash", dummy_hash)
    monkeypatch.setattr(login_service, "get_auth_settings", lambda: settings)
    monkeypatch.setattr("app.security.cookies.get_auth_settings", lambda: settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: settings)
    previous = app.dependency_overrides.get(auth_api.get_login_db)

    def override_login_db():
        yield session

    app.dependency_overrides[auth_api.get_login_db] = override_login_db
    try:
        yield SimpleNamespace(session=session, settings=settings)
    finally:
        if previous is None:
            app.dependency_overrides.pop(auth_api.get_login_db, None)
        else:
            app.dependency_overrides[auth_api.get_login_db] = previous


def add_test_user(
    session: FakeSession,
    *,
    email: str = EMAIL,
    active: bool = True,
) -> User:
    user = User(
        full_name="Synthetic User",
        email_normalized=email,
        password_hash=_TEST_HASHER.hash(PASSWORD),
        is_active=active,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    session.users[email] = user
    return user


def post_login(payload: dict) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            csrf_response = await client.get("/api/v1/auth/csrf")
            assert csrf_response.status_code == 200
            return await client.post(
                "/api/v1/auth/login",
                json=payload,
                headers={
                    "Origin": "http://localhost:5173",
                    "X-CSRF-Token": csrf_response.json()["csrf_token"],
                },
            )

    return asyncio.run(send_request())


def payload(**overrides) -> dict:
    data = {"email": f"  {EMAIL.upper()}  ", "password": PASSWORD}
    data.update(overrides)
    return data


def test_success_creates_digest_only_session_and_sets_cookie(login_context):
    user = add_test_user(login_context.session)
    response = post_login(payload())

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"id", "full_name", "email", "created_at"}
    assert body["id"] == str(user.id)
    assert body["email"] == EMAIL
    assert PASSWORD not in response.text
    assert "password_hash" not in response.text
    assert "token_hash" not in response.text

    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    morsel = cookie[login_context.settings.session_cookie_name]
    raw_token = morsel.value
    assert morsel["httponly"]
    assert morsel["samesite"] == "lax"
    assert morsel["path"] == "/"
    assert not morsel["secure"]
    assert "domain" not in response.headers["set-cookie"].lower()
    assert raw_token not in response.text

    assert login_context.session.commits == 1
    assert login_context.session.rollbacks == 0
    assert len(login_context.session.sessions) == 1
    stored = login_context.session.sessions[0]
    assert stored.user_id == user.id
    assert stored.token_hash == hash_session_token(raw_token)
    assert len(stored.token_hash) == 32
    assert raw_token.encode() not in stored.token_hash
    assert stored.revoked_at is None
    assert stored.expires_at.tzinfo is not None
    remaining = stored.expires_at - datetime.now(UTC)
    assert timedelta(minutes=29) < remaining <= timedelta(minutes=30)


def test_account_failure_limit_uses_normalized_email_for_known_and_unknown_users(
    login_context,
    monkeypatch,
    synthetic_rate_limit_settings,
):
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: replace(synthetic_rate_limit_settings, login_account_max=2),
    )

    known_email = "known.account@example.com"
    add_test_user(login_context.session, email=known_email)
    known_failure = post_login(
        payload(email=known_email, password="wrong synthetic password")
    )
    missing_email = "missing.account@example.com"
    first = post_login(payload(email=missing_email, password="wrong synthetic password"))
    second = post_login(payload(email=missing_email.upper(), password="wrong synthetic password"))
    blocked = post_login(payload(email=missing_email, password="wrong synthetic password"))

    assert known_failure.status_code == first.status_code == second.status_code == 401
    assert known_failure.json() == first.json() == second.json() == {
        "detail": "Invalid email or password."
    }
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Too many requests. Please try again later."}
    assert missing_email not in blocked.text
    assert "password" not in blocked.text.lower()


def test_successful_login_resets_account_failures_but_invalid_csrf_does_not(
    login_context,
    monkeypatch,
    synthetic_rate_limit_settings,
):
    limited_settings = replace(
        synthetic_rate_limit_settings,
        login_ip_max=10,
        login_account_max=2,
    )
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: limited_settings,
    )
    add_test_user(login_context.session)

    async def invalid_csrf_request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            csrf_response = await client.get("/api/v1/auth/csrf")
            assert csrf_response.status_code == 200
            return await client.post(
                "/api/v1/auth/login",
                json=payload(),
                headers={
                    "Origin": "http://localhost:5173",
                    "X-CSRF-Token": "invalid-synthetic-token",
                },
            )

    assert asyncio.run(invalid_csrf_request()).status_code == 403
    assert post_login(payload(password="wrong synthetic password")).status_code == 401
    assert post_login(payload()).status_code == 200

    assert post_login(payload(password="wrong synthetic password")).status_code == 401
    assert post_login(payload(password="wrong synthetic password")).status_code == 401
    blocked = post_login(payload(password="wrong synthetic password"))
    assert blocked.status_code == 429


def test_successful_login_does_not_reset_the_ip_request_budget(
    login_context,
    monkeypatch,
    synthetic_rate_limit_settings,
):
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: replace(
            synthetic_rate_limit_settings,
            login_ip_max=2,
            login_account_max=5,
        ),
    )
    add_test_user(login_context.session)

    assert post_login(payload()).status_code == 200
    assert post_login(payload()).status_code == 200
    blocked = post_login(payload())

    assert blocked.status_code == 429
    assert blocked.headers["cache-control"] == "no-store"
    assert int(blocked.headers["retry-after"]) > 0


def test_login_preserves_password_whitespace_and_normalizes_email(login_context):
    add_test_user(login_context.session)
    response = post_login(payload())
    assert response.status_code == 200
    assert len(login_context.session.sessions) == 1


@pytest.mark.parametrize("case", ["wrong_password", "unknown_email", "inactive"])
def test_credential_failures_have_same_response_and_no_cookie(login_context, case):
    if case == "inactive":
        add_test_user(login_context.session, active=False)
        request = payload()
    elif case == "wrong_password":
        add_test_user(login_context.session)
        request = payload(password="incorrect synthetic password")
    else:
        request = payload(email="unknown@example.com")

    response = post_login(request)

    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid email or password."}
    assert response.headers["cache-control"] == "no-store"
    assert "set-cookie" not in response.headers
    assert login_context.session.sessions == []
    assert login_context.session.commits == 0


def test_unknown_user_performs_dummy_password_verification(monkeypatch, login_context):
    observed = []
    original = login_service.verify_password

    def record_verification(password, encoded_hash):
        observed.append((password, encoded_hash))
        return original(password, encoded_hash)

    monkeypatch.setattr(login_service, "verify_password", record_verification)
    response = post_login(payload(email="unknown@example.com"))
    assert response.status_code == 401
    assert observed == [(PASSWORD, login_service._dummy_hash)]


@pytest.mark.parametrize(
    "request_payload",
    [
        {"email": "invalid", "password": PASSWORD},
        {"email": EMAIL, "password": ""},
        {"email": EMAIL, "password": "x" * 129},
        {"email": "x" * 321 + "@example.com", "password": PASSWORD},
        {"email": EMAIL, "password": PASSWORD, "is_active": True},
    ],
)
def test_invalid_login_input_is_sanitized_and_not_echoed(
    login_context,
    request_payload,
):
    response = post_login(request_payload)
    assert response.status_code == 422
    assert PASSWORD not in response.text
    assert "set-cookie" not in response.headers
    assert response.headers["cache-control"] == "no-store"


def test_database_lookup_failure_rolls_back_without_cookie(login_context):
    login_context.session.lookup_error = OperationalError("SELECT", {}, FakeDatabaseError())
    response = post_login(payload())
    assert response.status_code == 503
    assert response.json() == {"detail": "Authentication is temporarily unavailable."}
    assert login_context.session.rollbacks == 1
    assert "set-cookie" not in response.headers
    assert "synthetic" not in response.text


def test_failed_session_commit_rolls_back_without_cookie(login_context):
    add_test_user(login_context.session)
    login_context.session.commit_error = OperationalError("INSERT", {}, FakeDatabaseError())
    response = post_login(payload())
    assert response.status_code == 503
    assert login_context.session.rollbacks == 1
    assert login_context.session.sessions == []
    assert "set-cookie" not in response.headers


def test_password_verification_failure_is_sanitized_and_rolled_back(
    monkeypatch,
    login_context,
):
    add_test_user(login_context.session)

    def fail_verification(_password, _encoded_hash):
        raise login_service.PasswordSecurityError(
            "synthetic password and hash backend detail"
        )

    monkeypatch.setattr(login_service, "verify_password", fail_verification)
    response = post_login(payload())

    assert response.status_code == 500
    assert response.json() == {"detail": "Authentication could not be completed."}
    assert PASSWORD not in response.text
    assert "synthetic password and hash backend detail" not in response.text
    assert login_context.session.rollbacks == 1
    assert "set-cookie" not in response.headers


def test_production_configuration_sets_secure_cookie(monkeypatch, login_context):
    from app.security import cookies

    production_settings = AuthSettings(
        _env_file=None,
        app_env="production",
        cookie_secure=True,
        session_expire_minutes=30,
    )
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: production_settings)
    add_test_user(login_context.session)
    response = post_login(payload())
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_successive_logins_create_fresh_tokens(login_context):
    add_test_user(login_context.session)
    first = post_login(payload())
    second = post_login(payload())
    first_cookie = SimpleCookie(first.headers["set-cookie"])
    second_cookie = SimpleCookie(second.headers["set-cookie"])
    name = login_context.settings.session_cookie_name
    first_token = first_cookie[name].value
    second_token = second_cookie[name].value
    assert first_token != second_token
    assert login_context.session.sessions[0].token_hash != hashlib.sha256(
        second_token.encode("ascii")
    ).digest()
