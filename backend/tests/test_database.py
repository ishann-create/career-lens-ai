"""Database configuration and health checks tested without PostgreSQL."""

import asyncio

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app.api import database as database_api
from app.core import config as database_config
from app.core.config import DatabaseConfigurationError, DatabaseSettings
from app.db import session as db_session
from app.main import app


def valid_settings(**overrides):
    values = {
        "app_env": "test",
        "db_host": "localhost",
        "db_port": 5432,
        "db_name": "career_lens_test",
        "db_user": "career_lens_test_user",
        "db_password": "synthetic-test-password",
        "db_schema": "career_lens_test",
    }
    values.update(overrides)
    return DatabaseSettings(_env_file=None, **values)


def test_database_settings_validate_schema_and_port():
    assert valid_settings().db_schema == "career_lens_test"
    with pytest.raises(ValueError):
        valid_settings(db_port=65536)
    with pytest.raises(ValueError):
        valid_settings(db_schema="unsafe-name")


def test_url_uses_psycopg3_and_masks_password():
    settings = valid_settings(db_password="special:/?# password")

    url = db_session.create_database_url(settings)

    assert url.drivername == "postgresql+psycopg"
    assert url.password == "special:/?# password"
    assert "special:/?# password" not in str(url)


def test_get_database_settings_uses_env_before_dotenv(monkeypatch, tmp_path):
    dotenv_path = tmp_path / ".env"
    dotenv_path.write_text(
        "APP_ENV=dotenv\nDB_HOST=dotenv-host\nDB_PORT=5432\n"
        "DB_NAME=dotenv-db\nDB_USER=dotenv-user\nDB_PASSWORD=dotenv-secret\n"
        "DB_SCHEMA=dotenv_schema\n",
        encoding="utf-8",
    )
    for name in (
        "APP_ENV",
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "DB_SCHEMA",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_HOST", "environment-host")

    settings = DatabaseSettings(_env_file=dotenv_path)

    assert settings.db_host == "environment-host"
    assert settings.db_name == "dotenv-db"
    assert "dotenv-secret" not in repr(settings)


def test_missing_required_settings_raise_sanitized_error(monkeypatch):
    from pydantic import ValidationError

    for name in (
        "APP_ENV",
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "DB_SCHEMA",
    ):
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValidationError):
        DatabaseSettings(_env_file=None)

    monkeypatch.setattr(
        database_config,
        "DatabaseSettings",
        lambda: (_ for _ in ()).throw(ValueError("synthetic-test-password")),
    )

    with pytest.raises(DatabaseConfigurationError) as error:
        database_config.get_database_settings()

    assert "synthetic-test-password" not in str(error.value)


def test_engine_is_created_lazily_and_reused(monkeypatch):
    calls = []

    class ReusableEngine:
        disposed = False

        def dispose(self):
            self.disposed = True

    fake_engine = ReusableEngine()
    monkeypatch.setattr(db_session, "_engine", None)
    monkeypatch.setattr(db_session, "get_database_settings", valid_settings)
    monkeypatch.setattr(db_session, "_create_engine", lambda settings: calls.append(settings) or fake_engine)

    assert db_session.get_engine() is fake_engine
    assert db_session.get_engine() is fake_engine
    assert len(calls) == 1

    db_session.dispose_engine()
    assert fake_engine.disposed is True


class FakeRows:
    def __init__(self, values):
        self.values = values

    def one(self):
        return self.values


class FakeResult:
    def __init__(self, values):
        self.values = values

    def mappings(self):
        return FakeRows(self.values)


class FakeConnection:
    def __init__(self, values=None, error=None):
        self.values = values
        self.error = error

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _query, parameters):
        assert parameters == {"schema_name": "career_lens_test"}
        if self.error:
            raise self.error
        return FakeResult(self.values)


class FakeEngine:
    def __init__(self, values=None, error=None):
        self.connection = FakeConnection(values, error)

    def connect(self):
        return self.connection


def database_row(**overrides):
    values = {
        "check_value": 1,
        "database_name": "career_lens_test",
        "application_user": "career_lens_test_user",
        "schema_name": "career_lens_test",
        "schema_usage": True,
    }
    values.update(overrides)
    return values


def call_health(monkeypatch, *, row=None, error=None, settings_error=False):
    if settings_error:
        monkeypatch.setattr(
            database_api,
            "get_database_settings",
            lambda: (_ for _ in ()).throw(DatabaseConfigurationError("safe")),
        )
    else:
        monkeypatch.setattr(database_api, "get_database_settings", valid_settings)
    monkeypatch.setattr(database_api, "get_engine", lambda: FakeEngine(row, error))
    return database_api.database_health()


def test_health_returns_exact_healthy_payload(monkeypatch):
    response = call_health(monkeypatch, row=database_row())

    assert response.model_dump() == {"status": "healthy", "database": "connected"}


@pytest.mark.parametrize(
    "change",
    [
        {"database_name": "wrong_db"},
        {"application_user": "wrong_user"},
        {"schema_name": "public"},
        {"schema_usage": False},
        {"check_value": 0},
    ],
)
def test_health_rejects_database_identity_or_access_mismatch(monkeypatch, change):
    response = call_health(monkeypatch, row=database_row(**change))

    assert response.status_code == 503
    assert response.body == b'{"status":"unhealthy","database":"unavailable"}'


@pytest.mark.parametrize("failure", ["configuration", "connection"])
def test_health_returns_sanitized_503_on_failures(monkeypatch, failure):
    response = call_health(
        monkeypatch,
        error=OperationalError("connection", {}, Exception("synthetic secret")),
        settings_error=failure == "configuration",
    )

    assert response.status_code == 503
    assert b"synthetic secret" not in response.body
    assert b"unavailable" in response.body


def test_database_health_route_is_registered_and_legacy_health_is_unchanged():
    async def fetch(path):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get(path)

    response = asyncio.run(fetch("/health"))

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}

    documented_paths = app.openapi()["paths"]
    assert "/api/v1/database/health" in documented_paths
    assert "get" in documented_paths["/api/v1/database/health"]


def test_session_dependency_closes_and_rolls_back_only_on_error(monkeypatch):
    class FakeSession:
        def __init__(self):
            self.closed = False
            self.rolled_back = False

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    session = FakeSession()
    monkeypatch.setattr(db_session, "get_engine", lambda: object())
    monkeypatch.setattr(db_session, "SessionLocal", lambda **_kwargs: session)

    dependency = db_session.get_db()
    assert next(dependency) is session
    with pytest.raises(RuntimeError):
        dependency.throw(RuntimeError("synthetic failure"))
    assert session.rolled_back is True
    assert session.closed is True

    session = FakeSession()
    monkeypatch.setattr(db_session, "SessionLocal", lambda **_kwargs: session)
    dependency = db_session.get_db()
    next(dependency)
    with pytest.raises(StopIteration):
        next(dependency)
    assert session.rolled_back is False
    assert session.closed is True
