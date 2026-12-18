"""Registration API tests using a synthetic in-memory session double."""

import asyncio
import logging
from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api import auth as auth_api
from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.db.session import get_db
from app.main import app
from app.models import User
from app.security.passwords import verify_password


EMAIL_CONSTRAINT = "uq_users_email_normalized"
SENSITIVE_DIAGNOSTIC_MARKERS = (
    "postgresql://synthetic-user:synthetic-password@synthetic-host/test-db",
    "synthetic-session-token",
    "synthetic-raw-sql-parameter",
)
SYNTHETIC_PASSWORD = "  Synthetic phrase café 雪 with spaces!  "


class FakeDatabaseError(Exception):
    def __init__(self, constraint_name=None):
        super().__init__(
            "synthetic database detail " + " ".join(SENSITIVE_DIAGNOSTIC_MARKERS)
        )
        self.sqlstate = "23505"
        self.diag = SimpleNamespace(constraint_name=constraint_name)


class FakeSession:
    """Implement only the Session operations used by registration."""

    def __init__(self):
        self.users: dict[str, User] = {}
        self.pending_user: User | None = None
        self.added: list[object] = []
        self.commits = 0
        self.rollbacks = 0
        self.commit_error: IntegrityError | None = None
        self.lookup_error: OperationalError | None = None

    def scalar(self, statement):
        if self.lookup_error is not None:
            raise self.lookup_error
        email = next(iter(statement.compile().params.values()))
        return self.users.get(email)

    def add(self, instance):
        self.added.append(instance)
        self.pending_user = instance

    def flush(self):
        assert self.pending_user is not None
        self.pending_user.id = uuid4()
        self.pending_user.created_at = datetime.now(UTC)

    def commit(self):
        if self.commit_error is not None:
            raise self.commit_error
        assert self.pending_user is not None
        self.users[self.pending_user.email_normalized] = self.pending_user
        self.pending_user = None
        self.commits += 1

    def rollback(self):
        self.pending_user = None
        self.rollbacks += 1


@pytest.fixture
def registration_session(monkeypatch):
    from app.services import registration_service
    from app.services import registration_diagnostics

    session = FakeSession()
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    monkeypatch.setattr(
        csrf_config,
        "get_csrf_settings",
        lambda: csrf_config.CsrfSettings(
            secret_key=b"R" * 32,
            cookie_name="career_lens_csrf",
            header_name="X-CSRF-Token",
            token_ttl_seconds=3600,
            trusted_origins=frozenset({"http://localhost:5173"}),
        ),
    )
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr("app.security.cookies.get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(
        registration_service,
        "get_auth_settings",
        lambda: AuthSettings(_env_file=None, app_env="testing"),
    )
    monkeypatch.setattr(
        registration_diagnostics,
        "get_auth_settings",
        lambda: AuthSettings(_env_file=None, app_env="testing"),
    )

    def override_get_db():
        yield session

    previous = app.dependency_overrides.get(get_db)
    previous_registration_dependency = app.dependency_overrides.get(
        auth_api.get_registration_db
    )
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[auth_api.get_registration_db] = override_get_db
    try:
        yield session
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous
        if previous_registration_dependency is None:
            app.dependency_overrides.pop(auth_api.get_registration_db, None)
        else:
            app.dependency_overrides[auth_api.get_registration_db] = (
                previous_registration_dependency
            )


def post_registration(payload: dict) -> httpx.Response:
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            csrf_response = await client.get("/api/v1/auth/csrf")
            assert csrf_response.status_code == 200
            return await client.post(
                "/api/v1/auth/register",
                json=payload,
                headers={
                    "Origin": "http://localhost:5173",
                    "X-CSRF-Token": csrf_response.json()["csrf_token"],
                },
            )

    return asyncio.run(send_request())


def registration_payload(**overrides) -> dict:
    payload = {
        "full_name": "  José 李  ",
        "email": "  Jane.Doe@Example.COM ",
        "password": SYNTHETIC_PASSWORD,
    }
    payload.update(overrides)
    return payload


def integrity_error(constraint_name: str | None) -> IntegrityError:
    return IntegrityError(
        "INSERT INTO users",
        {},
        FakeDatabaseError(constraint_name),
    )


def test_successful_registration_returns_only_public_account_fields(registration_session):
    response = post_registration(registration_payload())

    assert response.status_code == 201
    data = response.json()
    assert set(data) == {"id", "full_name", "email", "created_at"}
    assert data["full_name"] == "José 李"
    assert data["email"] == "jane.doe@example.com"
    assert isinstance(UUID(data["id"]), UUID)
    assert data["created_at"]
    assert registration_session.commits == 1
    assert registration_session.rollbacks == 0

    stored_user = registration_session.users["jane.doe@example.com"]
    assert stored_user.password_hash.startswith("$argon2id$")
    assert verify_password(SYNTHETIC_PASSWORD, stored_user.password_hash)
    assert SYNTHETIC_PASSWORD not in stored_user.password_hash
    assert all(isinstance(item, User) for item in registration_session.added)
    assert "set-cookie" not in response.headers
    assert "password" not in data
    assert "password_hash" not in data


def test_duplicate_email_is_case_insensitive(registration_session):
    first = post_registration(registration_payload())
    second = post_registration(
        registration_payload(email="JANE.DOE@example.com")
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"] == "An account with this email already exists."
    assert registration_session.commits == 1
    assert registration_session.rollbacks == 1
    assert len(registration_session.users) == 1


def test_concurrent_duplicate_uses_the_named_database_constraint(registration_session):
    registration_session.commit_error = integrity_error(EMAIL_CONSTRAINT)

    response = post_registration(registration_payload())

    assert response.status_code == 409
    assert response.json()["detail"] == "An account with this email already exists."
    assert registration_session.commits == 0
    assert registration_session.rollbacks == 1
    assert registration_session.users == {}


def test_unrelated_integrity_failure_is_not_reported_as_duplicate(registration_session):
    registration_session.commit_error = integrity_error("ck_users_full_name")

    response = post_registration(registration_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "Registration could not be completed."
    assert registration_session.rollbacks == 1
    assert registration_session.users == {}
    assert "synthetic database detail" not in response.text


def test_database_unavailable_returns_sanitized_503(registration_session, caplog):
    caplog.set_level(logging.ERROR, logger="app.services.registration_diagnostics")
    registration_session.lookup_error = OperationalError(
        "SELECT users",
        {"parameter": SENSITIVE_DIAGNOSTIC_MARKERS[2]},
        FakeDatabaseError(),
    )

    response = post_registration(registration_payload())

    assert response.status_code == 503
    assert response.json()["detail"] == "Registration is temporarily unavailable."
    assert registration_session.rollbacks == 1
    assert "synthetic database detail" not in response.text
    assert "stage=duplicate_lookup" in caplog.text
    assert "exception_class=OperationalError" in caplog.text
    assert "sqlstate=23505" in caplog.text
    assert "diagnostic_id=" in caplog.text
    assert SYNTHETIC_PASSWORD not in caplog.text
    assert "jane.doe@example.com" not in caplog.text
    assert "synthetic database detail" not in caplog.text
    assert "SELECT users" not in caplog.text
    for marker in SENSITIVE_DIAGNOSTIC_MARKERS:
        assert marker not in caplog.text
        assert marker not in response.text


def test_missing_database_configuration_returns_sanitized_503(
    monkeypatch,
    registration_session,
    caplog,
):
    from app.core.config import DatabaseConfigurationError

    caplog.set_level(logging.ERROR, logger="app.services.registration_diagnostics")
    app.dependency_overrides.pop(auth_api.get_registration_db, None)

    def unavailable_database():
        raise DatabaseConfigurationError(
            "synthetic database configuration detail "
            + " ".join(SENSITIVE_DIAGNOSTIC_MARKERS)
        )
        yield

    monkeypatch.setattr(auth_api, "get_db", unavailable_database)
    response = post_registration(registration_payload())

    assert response.status_code == 503
    assert response.json()["detail"] == "Registration is temporarily unavailable."
    assert "synthetic database configuration detail" not in response.text
    assert "stage=database_session_dependency" in caplog.text
    assert "exception_class=DatabaseConfigurationError" in caplog.text
    assert "synthetic database configuration detail" not in caplog.text
    for marker in SENSITIVE_DIAGNOSTIC_MARKERS:
        assert marker not in caplog.text
        assert marker not in response.text


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "valid@example.com", "password": SYNTHETIC_PASSWORD},
        {
            "full_name": "   ",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
        },
        {
            "full_name": "x" * 151,
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
        },
        {
            "full_name": "Valid Name",
            "email": "not-an-email",
            "password": SYNTHETIC_PASSWORD,
        },
        {"full_name": "Valid Name", "email": "valid@example.com"},
        {"full_name": "Valid Name", "email": "valid@example.com", "password": "short"},
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": "x" * 129,
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "is_active": True,
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "password_hash": "attacker-supplied-hash",
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "id": "00000000-0000-0000-0000-000000000001",
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "is_active": False,
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "created_at": "2026-01-01T00:00:00Z",
        },
        {
            "full_name": "Valid Name",
            "email": "valid@example.com",
            "password": SYNTHETIC_PASSWORD,
            "permissions": ["admin"],
        },
    ],
)
def test_invalid_or_privileged_registration_input_is_rejected_without_echo(
    registration_session,
    payload,
):
    response = post_registration(payload)

    assert response.status_code == 422
    assert SYNTHETIC_PASSWORD not in response.text
    assert "attacker-supplied-hash" not in response.text
    assert registration_session.users == {}
    assert registration_session.commits == 0


def test_invalid_email_response_does_not_echo_password(registration_session):
    secret = "synthetic secret password absent from errors"
    response = post_registration(
        registration_payload(email="invalid", password=secret)
    )

    assert response.status_code == 422
    assert secret not in response.text


def test_hashing_failure_rolls_back_and_returns_safe_error(monkeypatch, registration_session):
    from app.security import passwords

    class FailingHasher:
        def hash(self, _password):
            raise passwords.HashingError("synthetic secret hash backend detail")

    monkeypatch.setattr(passwords, "_PASSWORD_HASHER", FailingHasher())
    response = post_registration(registration_payload())

    assert response.status_code == 500
    assert response.json()["detail"] == "Registration could not be completed."
    assert SYNTHETIC_PASSWORD not in response.text
    assert "synthetic secret hash backend detail" not in response.text
    assert registration_session.rollbacks == 1
    assert registration_session.users == {}


def test_registration_ip_limit_returns_safe_retry_response(
    monkeypatch,
    registration_session,
    synthetic_rate_limit_settings,
):
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: replace(
            synthetic_rate_limit_settings,
            registration_ip_max=1,
            registration_ip_window=600,
        ),
    )
    first = post_registration(registration_payload())
    blocked = post_registration(registration_payload(email="second@example.com"))

    assert first.status_code == 201
    assert blocked.status_code == 429
    assert blocked.json() == {"detail": "Too many requests. Please try again later."}
    assert int(blocked.headers["retry-after"]) > 0
    assert blocked.headers["cache-control"] == "no-store"
    assert "second@example.com" not in blocked.text
