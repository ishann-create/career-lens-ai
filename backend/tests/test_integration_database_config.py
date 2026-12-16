"""Unit tests for fail-closed PostgreSQL integration-test configuration."""

import pytest
from sqlalchemy import URL

from app.db.integration_config import (
    IntegrationDatabaseConfigurationError,
    IntegrationDatabaseSettings,
    load_integration_database_settings,
)
from app.db.integration_safety import (
    IntegrationDatabaseSafetyError,
    validate_integration_database,
)


VALID_ENVIRONMENT = {
    "APP_ENV": "testing",
    "TEST_DB_HOST": "127.0.0.1",
    "TEST_DB_PORT": "5432",
    "TEST_DB_NAME": "career_lens_ai_test",
    "TEST_DB_USER": "career_lens_test_user",
    "TEST_DB_PASSWORD": "synthetic test password",
    "TEST_DB_SCHEMA": "career_lens",
}


def set_test_environment(monkeypatch, values=VALID_ENVIRONMENT):
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_test_database_settings_build_a_masked_url_with_special_password_characters(
    monkeypatch,
):
    values = dict(VALID_ENVIRONMENT)
    values["TEST_DB_PASSWORD"] = "synthetic%:/@? password"
    set_test_environment(monkeypatch, values)

    settings = load_integration_database_settings(env_file=None)
    database_settings = settings.as_database_settings()
    url = URL.create(
        drivername="postgresql+psycopg",
        username=database_settings.db_user,
        password=database_settings.db_password.get_secret_value(),
        host=database_settings.db_host,
        port=database_settings.db_port,
        database=database_settings.db_name,
    )

    assert settings.app_env == "testing"
    assert settings.database == "career_lens_ai_test"
    assert url.password == "synthetic%:/@? password"
    assert "synthetic%:/@? password" not in str(url)
    assert "**********" in repr(settings)


@pytest.mark.parametrize(
    "variable,unexpected_value",
    [
        ("APP_ENV", "development"),
        ("TEST_DB_HOST", "localhost"),
        ("TEST_DB_PORT", "5433"),
        ("TEST_DB_NAME", "career_lens_ai"),
        ("TEST_DB_USER", "career_lens_user"),
        ("TEST_DB_SCHEMA", "public"),
    ],
)
def test_unexpected_test_target_is_rejected_without_echoing_values(
    monkeypatch,
    variable,
    unexpected_value,
):
    set_test_environment(monkeypatch)
    monkeypatch.setenv(variable, unexpected_value)

    with pytest.raises(IntegrationDatabaseConfigurationError) as error:
        load_integration_database_settings(env_file=None)

    assert "synthetic test password" not in str(error.value)
    assert unexpected_value not in str(error.value)


def test_development_db_variables_are_never_used_as_test_fallback(monkeypatch):
    for name in VALID_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DB_HOST", "127.0.0.1")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "career_lens_ai")
    monkeypatch.setenv("DB_USER", "career_lens_user")
    monkeypatch.setenv("DB_PASSWORD", "synthetic-development-secret")
    monkeypatch.setenv("DB_SCHEMA", "career_lens")

    with pytest.raises(IntegrationDatabaseConfigurationError) as error:
        load_integration_database_settings(env_file=None)

    assert "synthetic-development-secret" not in str(error.value)


def test_missing_test_settings_report_safe_field_names(monkeypatch):
    for name in VALID_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(IntegrationDatabaseConfigurationError) as error:
        load_integration_database_settings(env_file=None)

    message = str(error.value).lower()
    assert "app_env" in message
    assert "password" in message
    assert "missing" in message
    assert "synthetic" not in str(error.value)


def test_environment_port_is_parsed_as_an_integer(monkeypatch):
    set_test_environment(monkeypatch)

    settings = load_integration_database_settings(env_file=None)

    assert settings.port == 5432
    assert isinstance(settings.port, int)


def test_app_environment_alias_is_read_without_test_db_prefix(monkeypatch):
    set_test_environment(monkeypatch)

    settings = load_integration_database_settings(env_file=None)

    assert settings.app_env == "testing"


def test_explicit_dotenv_file_loads_synthetic_settings(tmp_path, monkeypatch):
    for name in VALID_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    dotenv_file = tmp_path / ".env.test"
    dotenv_file.write_text(
        "\n".join(f"{name}={value}" for name, value in VALID_ENVIRONMENT.items()),
        encoding="utf-8",
    )

    settings = load_integration_database_settings(env_file=dotenv_file)

    assert settings.app_env == "testing"
    assert settings.port == 5432
    assert settings.database == "career_lens_ai_test"


def test_env_file_none_uses_environment_only(monkeypatch, tmp_path):
    for name in VALID_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)
    dotenv_file = tmp_path / ".env.test"
    dotenv_file.write_text(
        "\n".join(f"{name}={value}" for name, value in VALID_ENVIRONMENT.items()),
        encoding="utf-8",
    )

    with pytest.raises(IntegrationDatabaseConfigurationError):
        load_integration_database_settings(env_file=None)


def _configured_settings():
    return IntegrationDatabaseSettings(
        _env_file=None,
        app_env="testing",
        host="127.0.0.1",
        port=5432,
        database="career_lens_ai_test",
        username="career_lens_test_user",
        password="synthetic-password",
        schema_name="career_lens",
    )


class _SafetyQueryResult:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return self

    def one(self):
        return self.row


class _SafetyQueryConnection:
    def __init__(self, row):
        self.row = row

    def execute(self, *_args, **_kwargs):
        return _SafetyQueryResult(self.row)


def _safe_identity_row(settings):
    return {
        "database_name": settings.database,
        "application_user": settings.username,
        "login_user": settings.username,
        "schema_name": settings.schema_name,
        "schema_usage": True,
        "schema_create": True,
        "is_superuser": False,
    }


def test_database_safety_guard_accepts_only_the_expected_non_superuser_target():
    settings = _configured_settings()

    assert validate_integration_database(
        _SafetyQueryConnection(_safe_identity_row(settings)), settings
    ) is None


@pytest.mark.parametrize(
    "field,unsafe_value",
    [
        ("database_name", "career_lens_ai"),
        ("application_user", "career_lens_user"),
        ("login_user", "postgres"),
        ("schema_name", "public"),
        ("schema_usage", False),
        ("schema_create", False),
        ("is_superuser", True),
    ],
)
def test_database_safety_guard_rejects_unsafe_live_identity(field, unsafe_value):
    settings = _configured_settings()
    unsafe_row = _safe_identity_row(settings)
    unsafe_row[field] = unsafe_value

    with pytest.raises(IntegrationDatabaseSafetyError):
        validate_integration_database(_SafetyQueryConnection(unsafe_row), settings)
