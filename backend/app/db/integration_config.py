"""Fail-closed configuration for explicitly enabled PostgreSQL integration tests."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

from app.core.config import BACKEND_ROOT, DatabaseSettings


INTEGRATION_ENV_FILE = BACKEND_ROOT / ".env.test"
TEST_DATABASE_NAME = "career_lens_ai_test"
TEST_DATABASE_USER = "career_lens_test_user"
TEST_DATABASE_SCHEMA = "career_lens"
TEST_DATABASE_HOST = "127.0.0.1"
TEST_DATABASE_PORT = 5432


class IntegrationDatabaseConfigurationError(RuntimeError):
    """Raised without echoing values when test database settings are invalid."""


class IntegrationDatabaseSettings(BaseSettings):
    """Settings read only from APP_ENV and TEST_DB_* variables."""

    model_config = SettingsConfigDict(
        env_file=INTEGRATION_ENV_FILE,
        env_file_encoding="utf-8",
        # Every external variable is explicitly named on its field below.
        env_prefix="",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_env: Literal["testing"] = Field(validation_alias="APP_ENV")
    host: Literal["127.0.0.1"] = Field(validation_alias="TEST_DB_HOST")
    # Environment sources provide strings; int lets Pydantic Settings parse "5432".
    port: int = Field(ge=1, le=65535, validation_alias="TEST_DB_PORT")
    database: Literal["career_lens_ai_test"] = Field(
        validation_alias="TEST_DB_NAME"
    )
    username: Literal["career_lens_test_user"] = Field(
        validation_alias="TEST_DB_USER"
    )
    password: SecretStr = Field(validation_alias="TEST_DB_PASSWORD")
    schema_name: Literal["career_lens"] = Field(validation_alias="TEST_DB_SCHEMA")
    connect_timeout: int = Field(
        default=5,
        ge=1,
        le=60,
        validation_alias="TEST_DB_CONNECT_TIMEOUT",
    )

    @field_validator("password")
    @classmethod
    def require_non_empty_password(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value():
            raise ValueError("The test database password must not be empty.")
        return value

    @field_validator("port")
    @classmethod
    def require_test_port(cls, value: int) -> int:
        if value != TEST_DATABASE_PORT:
            raise ValueError("The test database must use the configured local port.")
        return value

    def as_database_settings(self) -> DatabaseSettings:
        """Adapt validated test values without consulting development settings."""
        return DatabaseSettings(
            _env_file=None,
            app_env=self.app_env,
            db_host=self.host,
            db_port=self.port,
            db_name=self.database,
            db_user=self.username,
            db_password=self.password,
            db_schema=self.schema_name,
            db_pool_size=1,
            db_max_overflow=0,
            db_pool_timeout=10,
            db_pool_recycle=1800,
            db_connect_timeout=self.connect_timeout,
        )


def load_integration_database_settings(
    *, env_file: Path | None = INTEGRATION_ENV_FILE
) -> IntegrationDatabaseSettings:
    """Load only dedicated testing settings and hide all invalid input values."""
    try:
        return IntegrationDatabaseSettings(_env_file=env_file)
    except ValidationError as error:
        safe_errors = error.errors(
            include_input=False,
            include_context=False,
            include_url=False,
        )
        safe_fields = set()
        for item in safe_errors:
            field_name = ".".join(str(part) for part in item.get("loc", ())) or "settings"
            error_type = str(item.get("type", ""))
            if error_type == "missing":
                category = "missing"
            elif error_type == "literal_error":
                category = "disallowed value"
            elif error_type.endswith("_parsing"):
                category = "invalid format"
            else:
                category = "invalid value"
            safe_fields.add(f"{field_name} ({category})")
        fields = ", ".join(sorted(safe_fields)) or "settings (invalid)"
        raise IntegrationDatabaseConfigurationError(
            "Dedicated test database settings are invalid. "
            f"Check these field(s): {fields}. Values are hidden."
        ) from None
    except (SettingsError, ValueError):
        raise IntegrationDatabaseConfigurationError(
            "Dedicated test database settings could not be loaded. "
            "Check APP_ENV and TEST_DB_* names in backend/.env.test; values are hidden."
        ) from None
