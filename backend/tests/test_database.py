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
        "database_url": None,
        "database_direct_url": None,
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


def test_database_url_normalizes_standard_postgres_url_and_preserves_options():
    settings = valid_settings(
        database_url=(
            "postgres://synthetic_user:p%40ss%3Aword@db.example.test:5432/appdb"
            "?channel_binding=require&application_name=career-lens-test"
        )
    )

    url = db_session.create_database_url(settings)

    assert url.drivername == "postgresql+psycopg"
    assert url.password == "p@ss:word"
    assert url.query["channel_binding"] == "require"
    assert url.query["application_name"] == "career-lens-test"
    assert "p@ss:word" not in str(url)


def test_local_database_configuration_remains_supported():
    settings = valid_settings()
    url = db_session.create_database_url(settings)

    assert url.host == "localhost"
    assert url.database == "career_lens_test"
    assert url.query == {}


def test_production_neon_url_requires_verified_tls_and_accepts_ca_file():
    settings = valid_settings(
        app_env="production",
        database_url=(
            "postgresql://synthetic_user:synthetic-secret@ep-test.neon.tech/appdb"
            "?channel_binding=require"
        ),
        db_sslrootcert="C:/synthetic/ca.pem",
    )

    url = db_session.create_database_url(settings)

    assert url.query["sslmode"] == "verify-full"
    assert url.query["sslrootcert"] == "C:/synthetic/ca.pem"
    assert url.query["channel_binding"] == "require"


def test_production_neon_rejects_unverified_tls():
    settings = valid_settings(
        app_env="production",
        database_url=(
            "postgresql://synthetic_user:synthetic-secret@ep-test.neon.tech/appdb"
            "?sslmode=require"
        ),
    )

    with pytest.raises(ValueError, match="verify-full"):
        db_session.create_database_url(settings)


def test_production_neon_rejects_ambiguous_tls_query_values():
    settings = valid_settings(
        app_env="production",
        database_url=(
            "postgresql://synthetic_user:synthetic-secret@ep-test.neon.tech/appdb"
            "?sslmode=require&sslmode=verify-full"
        ),
    )

    with pytest.raises(ValueError, match="ambiguous TLS"):
        db_session.create_database_url(settings)


def test_missing_database_target_is_rejected_without_setting_defaults():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        DatabaseSettings(
            _env_file=None,
            app_env="production",
            database_url=None,
            database_direct_url=None,
            db_schema="career_lens",
        )


def test_direct_url_is_selected_only_when_requested_for_migrations():
    settings = valid_settings(
        database_url="postgresql://app_user:app-pass@pooler.example.test/appdb",
        database_direct_url="postgresql://migration_user:migration-pass@direct.example.test/appdb",
    )

    assert db_session.create_database_url(settings).host == "pooler.example.test"
    direct_url = db_session.create_database_url(settings, prefer_direct=True)
    assert direct_url.host == "direct.example.test"


def test_neon_application_pool_is_capped_without_changing_local_pool_defaults(monkeypatch):
    captured = {}

    class EngineStub:
        def execution_options(self, **_options):
            return self

    def capture_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return EngineStub()

    monkeypatch.setattr(db_session, "create_engine", capture_engine)
    neon_settings = valid_settings(
        app_env="production",
        database_url="postgresql://synthetic:secret@ep-test.neon.tech/appdb",
    )

    db_session._create_engine(neon_settings)
    assert captured["pool_size"] == 2
    assert captured["max_overflow"] == 1

    local_settings = valid_settings()
    db_session._create_engine(local_settings)
    assert captured["pool_size"] == local_settings.db_pool_size == 5
    assert captured["max_overflow"] == local_settings.db_max_overflow == 5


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
        "DATABASE_URL",
        "DATABASE_DIRECT_URL",
        "DB_SSLMODE",
        "DB_SSLROOTCERT",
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
        "DATABASE_URL",
        "DATABASE_DIRECT_URL",
        "DB_SSLMODE",
        "DB_SSLROOTCERT",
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
