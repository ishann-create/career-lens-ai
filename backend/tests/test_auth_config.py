"""Configuration validation for authentication security helpers."""

import pytest
from pydantic import ValidationError

from app.core.auth_config import AuthSettings


@pytest.fixture(autouse=True)
def clear_auth_environment(monkeypatch):
    for variable in (
        "APP_ENV",
        "AUTH_SESSION_COOKIE_NAME",
        "AUTH_SESSION_EXPIRE_MINUTES",
        "AUTH_SESSION_TOKEN_BYTES",
        "AUTH_COOKIE_SECURE",
        "AUTH_COOKIE_SAMESITE",
        "AUTH_COOKIE_PATH",
        "AUTH_PASSWORD_MIN_LENGTH",
        "AUTH_PASSWORD_MAX_LENGTH",
    ):
        monkeypatch.delenv(variable, raising=False)


def settings(**overrides):
    values = {"_env_file": None, "app_env": "development"}
    values.update(overrides)
    return AuthSettings(**values)


def test_valid_development_settings_allow_local_http_cookie():
    configured = settings(app_env="development")

    assert configured.cookie_secure is False
    assert configured.cookie_samesite == "lax"
    assert configured.session_token_bytes >= 32


def test_missing_app_environment_is_rejected():
    with pytest.raises(ValidationError):
        AuthSettings(_env_file=None)


def test_valid_production_settings_require_and_allow_secure_cookie():
    configured = settings(app_env="production", cookie_secure=True)

    assert configured.cookie_secure is True


def test_production_rejects_insecure_cookie():
    with pytest.raises(ValidationError):
        settings(app_env="production", cookie_secure=False)


def test_samesite_none_requires_secure_cookie():
    with pytest.raises(ValidationError):
        settings(cookie_samesite="none", cookie_secure=False)


def test_invalid_samesite_is_rejected():
    with pytest.raises(ValidationError):
        settings(cookie_samesite="invalid")


@pytest.mark.parametrize("lifetime", [0, -1, 60 * 24 * 365 + 1])
def test_invalid_session_lifetime_is_rejected(lifetime):
    with pytest.raises(ValidationError):
        settings(session_expire_minutes=lifetime)


@pytest.mark.parametrize("token_bytes", [0, 31, 257])
def test_invalid_token_entropy_is_rejected(token_bytes):
    with pytest.raises(ValidationError):
        settings(session_token_bytes=token_bytes)


@pytest.mark.parametrize(
    "overrides",
    [
        {"password_min_length": 14},
        {"password_min_length": 30, "password_max_length": 20},
        {"password_max_length": 129},
    ],
)
def test_weak_or_inconsistent_password_policy_is_rejected(overrides):
    with pytest.raises(ValidationError):
        settings(**overrides)


@pytest.mark.parametrize("name", ["bad name", "cookie;name", "", "name\r\nX: y"])
def test_invalid_cookie_name_is_rejected(name):
    with pytest.raises(ValidationError):
        settings(session_cookie_name=name)


@pytest.mark.parametrize("path", ["relative", "/bad;path", "/bad\r\npath"])
def test_invalid_cookie_path_is_rejected(path):
    with pytest.raises(ValidationError):
        settings(cookie_path=path)


def test_host_cookie_prefix_requires_secure_root_scope():
    with pytest.raises(ValidationError):
        settings(session_cookie_name="__Host-careerlens")

    configured = settings(
        session_cookie_name="__Host-careerlens",
        cookie_secure=True,
        cookie_path="/",
    )
    assert configured.session_cookie_name == "__Host-careerlens"


def test_environment_aliases_load_auth_settings_without_a_prefix(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_SESSION_COOKIE_NAME", "synthetic_auth_session")
    monkeypatch.setenv("AUTH_SESSION_EXPIRE_MINUTES", "120")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "true")
    monkeypatch.setenv("AUTH_COOKIE_SAMESITE", "strict")
    monkeypatch.setenv("AUTH_COOKIE_PATH", "/synthetic")
    monkeypatch.setenv("AUTH_SESSION_TOKEN_BYTES", "48")
    monkeypatch.setenv("AUTH_PASSWORD_MIN_LENGTH", "16")
    monkeypatch.setenv("AUTH_PASSWORD_MAX_LENGTH", "64")

    configured = AuthSettings(_env_file=None)

    assert configured.app_env == "production"
    assert configured.session_cookie_name == "synthetic_auth_session"
    assert configured.session_expire_minutes == 120
    assert configured.cookie_samesite == "strict"
    assert configured.cookie_path == "/synthetic"
    assert configured.cookie_secure is True
    assert configured.session_token_bytes == 48
    assert configured.password_min_length == 16
    assert configured.password_max_length == 64


def test_database_and_integration_environment_variables_do_not_conflict(monkeypatch):
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DB_NAME", "synthetic_development_database")
    monkeypatch.setenv("TEST_DB_NAME", "synthetic_test_database")
    monkeypatch.setenv("TEST_DB_USER", "synthetic_test_role")

    configured = AuthSettings(_env_file=None)

    assert configured.app_env == "testing"
    assert configured.session_cookie_name == "career_lens_session"


def test_explicit_auth_environment_names_load_from_dotenv(tmp_path, monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("AUTH_SESSION_COOKIE_NAME", raising=False)
    dotenv = tmp_path / ".env.auth-test"
    dotenv.write_text(
        "\n".join(
            [
                "APP_ENV=testing",
                "AUTH_SESSION_COOKIE_NAME=synthetic_session",
                "AUTH_SESSION_EXPIRE_MINUTES=90",
                "AUTH_SESSION_TOKEN_BYTES=40",
                "AUTH_COOKIE_SECURE=true",
                "AUTH_COOKIE_SAMESITE=none",
                "AUTH_COOKIE_PATH=/synthetic",
                "AUTH_PASSWORD_MIN_LENGTH=18",
                "AUTH_PASSWORD_MAX_LENGTH=80",
            ]
        ),
        encoding="utf-8",
    )

    configured = AuthSettings(_env_file=dotenv)

    assert configured.app_env == "testing"
    assert configured.session_cookie_name == "synthetic_session"
    assert configured.session_expire_minutes == 90
    assert configured.session_token_bytes == 40
    assert configured.cookie_secure is True
    assert configured.cookie_samesite == "none"
    assert configured.cookie_path == "/synthetic"
    assert configured.password_min_length == 18
    assert configured.password_max_length == 80
