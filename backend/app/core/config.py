"""Secure, lazily loaded PostgreSQL configuration."""

from pathlib import Path
import re

from pydantic import (
    Field,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError


BACKEND_ROOT = Path(__file__).resolve().parents[2]
BACKEND_ENV_FILE = BACKEND_ROOT / ".env"
_SAFE_SCHEMA_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class DatabaseConfigurationError(RuntimeError):
    """Raised when database configuration is absent or invalid."""


class DatabaseSettings(BaseSettings):
    """Database-only settings, loaded when a database feature is requested."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str
    # A URL is useful for managed services such as Neon. Keep it secret because
    # its authority section can contain a username and password.
    database_url: SecretStr | None = None
    database_direct_url: SecretStr | None = None

    # The DB_* fields remain the local-development configuration path.
    db_host: str | None = None
    db_port: int | None = Field(default=None, ge=1, le=65535)
    db_name: str | None = None
    db_user: str | None = None
    db_password: SecretStr | None = None
    db_schema: str

    db_sslmode: str | None = None
    db_sslrootcert: str | None = None

    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_timeout: float = Field(default=10, gt=0, le=300)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_connect_timeout: int = Field(default=5, ge=1, le=60)

    @field_validator("app_env", "db_host", "db_name", "db_user", mode="before")
    @classmethod
    def require_non_empty_text(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("This setting must be a non-empty string.")
        return value.strip()

    @field_validator("db_password", mode="before")
    @classmethod
    def require_password(cls, value: object) -> object:
        if value is None:
            return None
        password = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(password, str) or password == "":
            raise ValueError("DB_PASSWORD must not be empty.")
        return value

    @field_validator("db_sslmode", mode="before")
    @classmethod
    def validate_ssl_mode(cls, value: object) -> str | None:
        if value is None or value == "":
            return None
        if not isinstance(value, str) or value.strip().lower() not in {
            "disable",
            "allow",
            "prefer",
            "require",
            "verify-ca",
            "verify-full",
        }:
            raise ValueError("DB_SSLMODE is not a supported PostgreSQL TLS mode.")
        return value.strip().lower()

    @field_validator("db_schema")
    @classmethod
    def validate_schema_identifier(cls, value: str) -> str:
        if not _SAFE_SCHEMA_NAME.fullmatch(value):
            raise ValueError(
                "DB_SCHEMA must be a lowercase PostgreSQL identifier of at most 63 characters."
            )
        return value

    @model_validator(mode="after")
    def require_a_database_target(self) -> "DatabaseSettings":
        """Require either an application URL or the complete local DB_* set."""
        if self.database_url is not None or self.database_direct_url is not None:
            for field_name, value in (
                ("DATABASE_URL", self.database_url),
                ("DATABASE_DIRECT_URL", self.database_direct_url),
            ):
                if value is not None and not value.get_secret_value().strip():
                    raise ValueError(f"{field_name} must not be empty.")
            return self
        local_values = (
            self.db_host,
            self.db_port,
            self.db_name,
            self.db_user,
            self.db_password,
        )
        if all(value is not None for value in local_values):
            return self
        raise ValueError(
            "Configure DATABASE_URL or all required local DB_* settings."
        )


def get_database_settings() -> DatabaseSettings:
    """Load validated settings without requiring them during app import."""
    try:
        return DatabaseSettings()
    except (ValidationError, SettingsError, ValueError) as error:
        raise DatabaseConfigurationError(
            "Database configuration is missing or invalid. Check the documented "
            "DATABASE_* and DB_* settings."
        ) from error
