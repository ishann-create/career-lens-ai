"""CSRF token, origin, cookie, and API integration tests."""

import asyncio
import base64
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from pydantic import SecretStr
from starlette.responses import Response

from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.main import app
from app.models import User, UserSession
from app.security import cookies
from app.security.csrf import (
    generate_csrf_token,
    is_trusted_request_origin,
    set_csrf_cookie,
    validate_csrf_token,
)
from app.security.csrf_dependencies import get_csrf_database
from app.security.dependencies import get_logout_db
from app.security.tokens import generate_session_token, hash_session_token


TRUSTED_ORIGIN = "http://localhost:5173"
TEST_CSRF_SETTINGS = CsrfSettings(
    secret_key=b"S" * 32,
    cookie_name="career_lens_csrf",
    header_name="X-CSRF-Token",
    token_ttl_seconds=900,
    trusted_origins=frozenset(
        {
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        }
    ),
)


class FakeSession:
    def __init__(self):
        self.sessions: dict[bytes, UserSession] = {}
        self.query_count = 0
        self.rollbacks = 0
        self.commits = 0
        self.added: list[object] = []

    def scalar(self, statement):
        self.query_count += 1
        token_hash = next(
            value
            for value in statement.compile().params.values()
            if isinstance(value, bytes)
        )
        return self.sessions.get(token_hash)

    def execute(self, _statement):
        return None

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def add(self, instance):
        self.added.append(instance)


@pytest.fixture
def csrf_context(monkeypatch):
    session = FakeSession()
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: TEST_CSRF_SETTINGS)
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: auth_settings)
    previous_csrf_db = app.dependency_overrides.get(get_csrf_database)
    previous_logout_db = app.dependency_overrides.get(get_logout_db)

    def override_db():
        yield session

    app.dependency_overrides[get_csrf_database] = override_db
    app.dependency_overrides[get_logout_db] = override_db
    try:
        yield SimpleNamespace(session=session, auth_settings=auth_settings)
    finally:
        if previous_csrf_db is None:
            app.dependency_overrides.pop(get_csrf_database, None)
        else:
            app.dependency_overrides[get_csrf_database] = previous_csrf_db
        if previous_logout_db is None:
            app.dependency_overrides.pop(get_logout_db, None)
        else:
            app.dependency_overrides[get_logout_db] = previous_logout_db


def make_authenticated_session(fake_session: FakeSession) -> tuple[str, UserSession]:
    user = User(
        full_name="CSRF Test User",
        email_normalized="csrf@example.com",
        password_hash="synthetic-hash",
        is_active=True,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    session_token = generate_session_token(
        settings=AuthSettings(_env_file=None, app_env="testing")
    )
    stored = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(session_token),
        created_at=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
        revoked_at=None,
    )
    stored.user = user
    fake_session.sessions[stored.token_hash] = stored
    return session_token, stored


def api_request(
    method: str,
    path: str,
    *,
    csrf_cookie: str | None = None,
    csrf_header: str | None = None,
    session_token: str | None = None,
    origin: str | None = TRUSTED_ORIGIN,
    referer: str | None = None,
    include_csrf_cookie: bool = True,
) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            if session_token is not None:
                client.cookies.set("career_lens_session", session_token)
            if include_csrf_cookie and csrf_cookie is not None:
                client.cookies.set(TEST_CSRF_SETTINGS.cookie_name, csrf_cookie)
            headers = {}
            if csrf_header is not None:
                headers[TEST_CSRF_SETTINGS.header_name] = csrf_header
            if origin is not None:
                headers["Origin"] = origin
            if referer is not None:
                headers["Referer"] = referer
            return await client.request(method, path, headers=headers)

    return asyncio.run(send_request())


def test_anonymous_token_generation_and_cookie_properties(csrf_context):
    async def send_request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get("/api/v1/auth/csrf")

    response = asyncio.run(send_request())
    token = response.json()["csrf_token"]

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert validate_csrf_token(token, settings=TEST_CSRF_SETTINGS)
    assert "set-cookie" in response.headers
    cookie_header = response.headers["set-cookie"].lower()
    assert "career_lens_csrf=" in cookie_header
    assert token.lower() in cookie_header
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "path=/" in cookie_header
    assert "max-age=900" in cookie_header


def test_csrf_cookie_uses_secure_auth_cookie_settings(monkeypatch):
    secure_auth_settings = AuthSettings(
        _env_file=None,
        app_env="production",
        cookie_secure=True,
        cookie_path="/api/v1/auth",
    )
    monkeypatch.setattr(
        "app.security.csrf.get_auth_settings",
        lambda: secure_auth_settings,
    )
    response = Response()
    token = generate_csrf_token(settings=TEST_CSRF_SETTINGS)

    set_csrf_cookie(response, token, settings=TEST_CSRF_SETTINGS)

    cookie_header = response.headers["set-cookie"].lower()
    assert "career_lens_csrf=" in cookie_header
    assert "path=/api/v1/auth" in cookie_header
    assert "secure" in cookie_header
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header


def test_authenticated_tokens_are_bound_to_one_session(csrf_context):
    session_token, _stored = make_authenticated_session(csrf_context.session)
    another_session = generate_session_token(settings=AuthSettings(
        _env_file=None,
        app_env="testing",
    ))
    anonymous = generate_csrf_token(settings=TEST_CSRF_SETTINGS)
    bound = generate_csrf_token(
        session_token=session_token,
        settings=TEST_CSRF_SETTINGS,
    )

    assert validate_csrf_token(bound, session_token=session_token, settings=TEST_CSRF_SETTINGS)
    assert not validate_csrf_token(anonymous, session_token=session_token, settings=TEST_CSRF_SETTINGS)
    assert not validate_csrf_token(bound, settings=TEST_CSRF_SETTINGS)
    assert not validate_csrf_token(bound, session_token=another_session, settings=TEST_CSRF_SETTINGS)


def test_csrf_endpoint_issues_authenticated_session_bound_token(csrf_context):
    session_token, _stored = make_authenticated_session(csrf_context.session)

    async def send_request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            client.cookies.set("career_lens_session", session_token)
            return await client.get("/api/v1/auth/csrf")

    response = asyncio.run(send_request())
    token = response.json()["csrf_token"]
    assert response.status_code == 200
    assert validate_csrf_token(
        token,
        session_token=session_token,
        settings=TEST_CSRF_SETTINGS,
    )
    assert not validate_csrf_token(token, settings=TEST_CSRF_SETTINGS)


def test_tokens_have_fresh_nonces_and_are_invalid_after_session_rotation():
    session_one = generate_session_token(settings=AuthSettings(_env_file=None, app_env="testing"))
    session_two = generate_session_token(settings=AuthSettings(_env_file=None, app_env="testing"))
    first = generate_csrf_token(session_token=session_one, settings=TEST_CSRF_SETTINGS)
    second = generate_csrf_token(session_token=session_one, settings=TEST_CSRF_SETTINGS)

    assert first != second
    assert validate_csrf_token(first, session_token=session_one, settings=TEST_CSRF_SETTINGS)
    assert not validate_csrf_token(first, session_token=session_two, settings=TEST_CSRF_SETTINGS)


@pytest.mark.parametrize(
    "invalid_token",
    [
        "not-a-csrf-token",
        "v1.1.2.bad%nonce.not-a-signature",
        "x" * 513,
    ],
)
def test_malformed_and_oversized_tokens_are_rejected(invalid_token):
    assert not validate_csrf_token(invalid_token, settings=TEST_CSRF_SETTINGS)


def test_tampered_and_expired_tokens_are_rejected():
    now = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)
    token = generate_csrf_token(settings=TEST_CSRF_SETTINGS, now=now)
    parts = token.split(".")
    parts[-1] = ("A" if parts[-1][0] != "A" else "B") + parts[-1][1:]
    tampered = ".".join(parts)
    expired = generate_csrf_token(
        settings=TEST_CSRF_SETTINGS,
        now=now - timedelta(seconds=TEST_CSRF_SETTINGS.token_ttl_seconds + 1),
    )

    assert not validate_csrf_token(tampered, settings=TEST_CSRF_SETTINGS, now=now)
    assert not validate_csrf_token(expired, settings=TEST_CSRF_SETTINGS, now=now)


def test_trusted_origin_and_referer_rules():
    from starlette.requests import Request

    def request_with_headers(headers):
        return Request(
            {
                "type": "http",
                "http_version": "1.1",
                "method": "POST",
                "scheme": "http",
                "path": "/",
                "raw_path": b"/",
                "query_string": b"",
                "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
                "server": ("testserver", 80),
                "client": ("testclient", 123),
            }
        )

    assert is_trusted_request_origin(
        request_with_headers({"Origin": TRUSTED_ORIGIN}),
        TEST_CSRF_SETTINGS,
    )
    assert is_trusted_request_origin(
        request_with_headers({"Referer": f"{TRUSTED_ORIGIN}/docs"}),
        TEST_CSRF_SETTINGS,
    )
    assert not is_trusted_request_origin(
        request_with_headers({"Origin": "https://attacker.example"}),
        TEST_CSRF_SETTINGS,
    )
    assert not is_trusted_request_origin(
        request_with_headers({"Origin": "null"}),
        TEST_CSRF_SETTINGS,
    )
    assert not is_trusted_request_origin(request_with_headers({}), TEST_CSRF_SETTINGS)
    assert not is_trusted_request_origin(
        request_with_headers({"Referer": "https://attacker.example/page"}),
        TEST_CSRF_SETTINGS,
    )


@pytest.mark.parametrize(
    "failure_case",
    ["missing_header", "missing_cookie", "mismatch", "tampered", "invalid_origin", "null_origin", "missing_origin"],
)
def test_logout_rejects_invalid_csrf_before_revocation(csrf_context, failure_case):
    session_token, stored = make_authenticated_session(csrf_context.session)
    csrf_token = generate_csrf_token(
        session_token=session_token,
        settings=TEST_CSRF_SETTINGS,
    )
    cookie_token = csrf_token
    header_token = csrf_token
    origin = TRUSTED_ORIGIN
    referer = None
    include_cookie = True
    if failure_case == "missing_header":
        header_token = None
    elif failure_case == "missing_cookie":
        include_cookie = False
    elif failure_case == "mismatch":
        header_token = generate_csrf_token(settings=TEST_CSRF_SETTINGS)
    elif failure_case == "tampered":
        cookie_token = csrf_token[:-1] + ("A" if csrf_token[-1] != "A" else "B")
        header_token = cookie_token
    elif failure_case == "invalid_origin":
        origin = "https://attacker.example"
    elif failure_case == "null_origin":
        origin = "null"
    elif failure_case == "missing_origin":
        origin = None

    response = api_request(
        "POST",
        "/api/v1/auth/logout",
        csrf_cookie=cookie_token,
        csrf_header=header_token,
        session_token=session_token,
        origin=origin,
        referer=referer,
        include_csrf_cookie=include_cookie,
    )

    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed."}
    assert stored.revoked_at is None
    assert csrf_token not in response.text
    assert session_token not in response.text


def test_valid_anonymous_csrf_allows_logout_and_clears_csrf_cookie(csrf_context):
    token = generate_csrf_token(settings=TEST_CSRF_SETTINGS)
    response = api_request(
        "POST",
        "/api/v1/auth/logout",
        csrf_cookie=token,
        csrf_header=token,
    )

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    set_cookies = response.headers.get_list("set-cookie")
    assert any("career_lens_session=" in item for item in set_cookies)
    assert any("career_lens_csrf=" in item for item in set_cookies)


def test_origin_bound_authenticated_token_is_required_for_logged_in_logout(csrf_context):
    session_token, stored = make_authenticated_session(csrf_context.session)
    anonymous = generate_csrf_token(settings=TEST_CSRF_SETTINGS)
    response = api_request(
        "POST",
        "/api/v1/auth/logout",
        csrf_cookie=anonymous,
        csrf_header=anonymous,
        session_token=session_token,
    )
    assert response.status_code == 403
    assert stored.revoked_at is None


def test_swagger_header_and_cors_preflight_are_supported(monkeypatch):
    monkeypatch.setenv("CSRF_HEADER_NAME", "X-CSRF-Token")
    monkeypatch.setattr(app, "openapi_schema", None)
    schema = app.openapi()
    parameters = schema["paths"]["/api/v1/auth/logout"]["post"].get("parameters", [])
    assert any(
        item.get("in") == "header" and item.get("name") == "X-CSRF-Token"
        for item in parameters
    )
    workspace_parameters = schema["paths"]["/api/v1/resumes/extract"]["post"].get("parameters", [])
    assert any(
        item.get("in") == "header" and item.get("name") == "X-CSRF-Token"
        for item in workspace_parameters
    )

    async def send_preflight():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.options(
                "/api/v1/auth/logout",
                headers={
                    "Origin": TRUSTED_ORIGIN,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "x-csrf-token",
                },
            )

    response = asyncio.run(send_preflight())
    assert response.status_code == 200
    assert "x-csrf-token" in response.headers["access-control-allow-headers"].lower()
    assert response.headers["access-control-allow-credentials"] == "true"


def test_csrf_configuration_decodes_base64url_secret_without_reading_dotenv(monkeypatch):
    key = b"synthetic random test key material"
    encoded_key = base64.urlsafe_b64encode(key).rstrip(b"=").decode("ascii")
    monkeypatch.setattr(
        csrf_config,
        "_CsrfEnvironment",
        lambda: SimpleNamespace(
            secret_key=SecretStr(encoded_key),
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=900,
            trusted_origins_csv=(
                "http://localhost:5173,http://localhost:8000"
            ),
        ),
    )

    settings = csrf_config.get_csrf_settings()

    assert settings.secret_key == key
    assert settings.trusted_origins == frozenset(
        {"http://localhost:5173", "http://localhost:8000"}
    )
    assert encoded_key not in repr(settings)


def test_weak_csrf_secret_configuration_error_is_sanitized(monkeypatch):
    private_value = "synthetic-short-secret-value"
    monkeypatch.setattr(
        csrf_config,
        "_CsrfEnvironment",
        lambda: SimpleNamespace(
            secret_key=SecretStr(private_value),
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=900,
            trusted_origins_csv="http://localhost:5173",
        ),
    )

    with pytest.raises(csrf_config.CsrfConfigurationError) as error:
        csrf_config.get_csrf_settings()

    assert private_value not in str(error.value)
