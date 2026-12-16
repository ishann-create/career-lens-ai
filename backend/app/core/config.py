"""Secure, lazily loaded PostgreSQL configuration."""

from pathlib import Path
import re

from pydantic import Field, SecretStr, ValidationError, field_validator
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
    db_host: str
    db_port: int = Field(ge=1, le=65535)
    db_name: str
    db_user: str
    db_password: SecretStr
    db_schema: str

    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=100)
    db_pool_timeout: float = Field(default=10, gt=0, le=300)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_connect_timeout: int = Field(default=5, ge=1, le=60)

    @field_validator("app_env", "db_host", "db_name", "db_user", mode="before")
    @classmethod
    def require_non_empty_text(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("This setting must be a non-empty string.")
        return value.strip()

    @field_validator("db_password", mode="before")
    @classmethod
    def require_password(cls, value: object) -> object:
        password = value.get_secret_value() if isinstance(value, SecretStr) else value
        if not isinstance(password, str) or password == "":
            raise ValueError("DB_PASSWORD must not be empty.")
        return value

    @field_validator("db_schema")
    @classmethod
    def validate_schema_identifier(cls, value: str) -> str:
        if not _SAFE_SCHEMA_NAME.fullmatch(value):
            raise ValueError(
                "DB_SCHEMA must be a lowercase PostgreSQL identifier of at most 63 characters."
            )
        return value


def get_database_settings() -> DatabaseSettings:
    """Load validated settings without requiring them during app import."""
    try:
        return DatabaseSettings()
    except (ValidationError, SettingsError, ValueError) as error:
        raise DatabaseConfigurationError(
            "Database configuration is missing or invalid. Check the documented DB_* settings."
        ) from error
