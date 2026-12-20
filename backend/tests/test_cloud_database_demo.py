"""Tests for explicit cloud diagnostic configuration without network access."""

from pathlib import Path

import pytest
from sqlalchemy.exc import OperationalError

from cloud_database_demo import (
    CloudDatabaseConfigurationError,
    CloudDatabaseDiagnosticError,
    load_explicit_settings,
    run_diagnostic,
    validate_neon_target,
)
from app.core.config import DatabaseSettings


def test_explicit_env_file_is_used_without_process_environment_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    env_file = tmp_path / ".env.production"
    env_file.write_text(
        "APP_ENV=production\nDB_SCHEMA=career_lens\n"
        "DATABASE_URL=postgresql://synthetic_user:synthetic-pass@ep-test.neon.tech/appdb\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_NAME", "local_database_must_not_be_used")

    settings = load_explicit_settings(env_file)
    url = validate_neon_target(settings)

    assert url.host == "ep-test.neon.tech"
    assert settings.db_host is None
    assert url.query["sslmode"] == "verify-full"


def test_explicit_env_file_refuses_local_database_fallback(tmp_path: Path):
    env_file = tmp_path / ".env.production"
    env_file.write_text(
        "APP_ENV=production\nDB_SCHEMA=career_lens\n"
        "DB_HOST=127.0.0.1\nDB_PORT=5432\nDB_NAME=local_db\n"
        "DB_USER=local_user\nDB_PASSWORD=synthetic-pass\n",
        encoding="utf-8",
    )

    with pytest.raises(CloudDatabaseConfigurationError, match="local fallback is disabled"):
        load_explicit_settings(env_file)


def test_missing_explicit_env_file_fails_safely(tmp_path: Path):
    with pytest.raises(CloudDatabaseConfigurationError, match="unavailable"):
        load_explicit_settings(tmp_path / "missing.env")


def test_neon_target_rejects_non_neon_host_without_connecting():
    settings = DatabaseSettings(
        _env_file=None,
        app_env="production",
        db_schema="career_lens",
        database_direct_url=None,
        database_url="postgresql://synthetic_user:synthetic-pass@localhost/appdb",
    )

    with pytest.raises(CloudDatabaseConfigurationError, match="not a Neon endpoint"):
        validate_neon_target(settings)


def test_settings_repr_and_diagnostic_validation_do_not_expose_credentials():
    secret = "diagnostic-credential-do-not-show"
    settings = DatabaseSettings(
        _env_file=None,
        app_env="production",
        db_schema="career_lens",
        database_direct_url=None,
        database_url=(
            f"postgresql://synthetic_user:{secret}@ep-test.neon.tech/appdb"
            "?sslmode=verify-full&channel_binding=require"
        ),
    )

    url = validate_neon_target(settings)

    assert secret not in repr(settings)
    assert secret not in str(url)


def neon_settings(**overrides: object) -> DatabaseSettings:
    values: dict[str, object] = {
        "_env_file": None,
        "app_env": "production",
        "db_schema": "career_lens",
        "database_url": (
            "postgresql://synthetic_user:synthetic-pass@ep-test.neon.tech/appdb"
            "?channel_binding=require"
        ),
        "database_direct_url": None,
        "db_sslrootcert": "/synthetic/ca-bundle.pem",
    }
    values.update(overrides)
    return DatabaseSettings(**values)


class FakeResult:
    def __init__(self, *, row: dict[str, object] | None = None, value: object = None):
        self.row = row
        self.value = value

    def mappings(self):
        return self

    def one(self):
        return self.row

    def scalar_one(self):
        return self.value

    def scalar_one_or_none(self):
        return self.value


class FakePsycopgConnection:
    def __init__(self, ssl_in_use: bool | None):
        self.pgconn = None if ssl_in_use is None else FakePgconn(ssl_in_use)


class FakePgconn:
    def __init__(self, ssl_in_use: bool):
        self.ssl_in_use = ssl_in_use


class FakeSqlAlchemyConnection:
    def __init__(self, *, client_tls: bool | None, server_tls: bool):
        self.connection = type(
            "DriverProxy",
            (),
            {"driver_connection": FakePsycopgConnection(client_tls)},
        )()
        self.server_tls = server_tls

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, statement, _parameters=None):
        statement_text = str(statement)
        if statement_text == "SELECT 1":
            return FakeResult(value=1)
        if "pg_stat_ssl" in statement_text:
            return FakeResult(
                row={
                    "ssl": self.server_tls,
                    "version": "TLSv1.3" if self.server_tls else None,
                    "cipher": "synthetic-cipher" if self.server_tls else None,
                }
            )
        return FakeResult(
            row={
                "database_name": "appdb",
                "role_name": "synthetic_user",
                "schema_exists": True,
                "schema_usage": True,
                "schema_create": True,
                "database_create": False,
                "table_count": 9,
                "version_table_exists": False,
            }
        )


class FakeEngine:
    def __init__(self, connection):
        self.connection = connection
        self.disposed = False

    def connect(self):
        return self.connection

    def dispose(self):
        self.disposed = True


def test_psycopg_client_tls_and_connection_parameters_are_preserved(monkeypatch):
    captured: dict[str, object] = {}
    engine = FakeEngine(FakeSqlAlchemyConnection(client_tls=True, server_tls=True))

    def fake_create_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return engine

    monkeypatch.setattr("cloud_database_demo.create_engine", fake_create_engine)
    settings = neon_settings()
    url = validate_neon_target(settings)
    run_diagnostic(settings, url)

    assert url.query["sslmode"] == "verify-full"
    assert url.query["sslrootcert"] == "/synthetic/ca-bundle.pem"
    assert url.query["channel_binding"] == "require"
    assert captured["url"].query == url.query


def test_proxy_side_pg_stat_ssl_false_is_supplementary(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    engine = FakeEngine(FakeSqlAlchemyConnection(client_tls=True, server_tls=False))
    monkeypatch.setattr("cloud_database_demo.create_engine", lambda *_args, **_kwargs: engine)
    settings = neon_settings()

    run_diagnostic(settings, validate_neon_target(settings))
    output = capsys.readouterr().out

    assert "Client-to-proxy TLS: active" in output
    assert "PostgreSQL-side pg_stat_ssl: reports TLS inactive" in output
    assert engine.disposed is True


def test_verified_connection_is_reported_when_client_state_api_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    engine = FakeEngine(FakeSqlAlchemyConnection(client_tls=None, server_tls=False))
    monkeypatch.setattr("cloud_database_demo.create_engine", lambda *_args, **_kwargs: engine)
    settings = neon_settings()

    run_diagnostic(settings, validate_neon_target(settings))
    output = capsys.readouterr().out

    assert "verify-full connection succeeded" in output
    assert "direct negotiated-state inspection unavailable" in output


def test_verified_mode_defaults_securely_when_tls_option_is_omitted():
    settings = neon_settings(
        database_url="postgresql://synthetic_user:synthetic-pass@ep-test.neon.tech/appdb"
    )

    assert validate_neon_target(settings).query["sslmode"] == "verify-full"


def test_insecure_neon_ssl_mode_is_rejected():
    settings = neon_settings(
        database_url=(
            "postgresql://synthetic_user:synthetic-pass@ep-test.neon.tech/appdb"
            "?sslmode=require"
        )
    )

    with pytest.raises(CloudDatabaseConfigurationError):
        validate_neon_target(settings)


def test_client_tls_false_fails_closed(monkeypatch: pytest.MonkeyPatch):
    engine = FakeEngine(FakeSqlAlchemyConnection(client_tls=False, server_tls=False))
    monkeypatch.setattr("cloud_database_demo.create_engine", lambda *_args, **_kwargs: engine)
    settings = neon_settings()

    with pytest.raises(CloudDatabaseDiagnosticError) as error:
        run_diagnostic(settings, validate_neon_target(settings))

    assert error.value.stage == "client_tls_inspection"
    assert error.value.exception_class == "UnencryptedClientConnection"
    assert engine.disposed is True


def test_certificate_verification_connection_failure_is_stage_labeled_and_sanitized(
    monkeypatch: pytest.MonkeyPatch,
):
    secret_text = "synthetic-certificate-detail-and-credential"
    certificate_error = OperationalError(
        f"certificate verification failed: {secret_text}",
        {},
        RuntimeError(secret_text),
    )

    class FailedEngine:
        def connect(self):
            raise certificate_error

        def dispose(self):
            pass

    monkeypatch.setattr(
        "cloud_database_demo.create_engine",
        lambda *_args, **_kwargs: FailedEngine(),
    )
    settings = neon_settings()

    with pytest.raises(CloudDatabaseDiagnosticError) as error:
        run_diagnostic(settings, validate_neon_target(settings))

    assert error.value.stage == "connection"
    assert error.value.exception_class == "OperationalError"
    assert secret_text not in str(error.value)


def test_database_identity_mismatch_is_stage_labeled_and_sanitized(
    monkeypatch: pytest.MonkeyPatch,
):
    connection = FakeSqlAlchemyConnection(client_tls=True, server_tls=False)
    original_execute = connection.execute

    def wrong_identity(statement, parameters=None):
        result = original_execute(statement, parameters)
        if "pg_stat_ssl" not in str(statement) and str(statement) != "SELECT 1":
            result.row["database_name"] = "other_database"
        return result

    connection.execute = wrong_identity
    engine = FakeEngine(connection)
    monkeypatch.setattr("cloud_database_demo.create_engine", lambda *_args, **_kwargs: engine)
    settings = neon_settings()

    with pytest.raises(CloudDatabaseDiagnosticError) as error:
        run_diagnostic(settings, validate_neon_target(settings))

    assert error.value.stage == "database_identity_and_privileges"
    assert error.value.exception_class == "DatabaseIdentityMismatch"
    assert engine.disposed is True
