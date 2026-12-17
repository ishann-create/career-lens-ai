"""Validated settings for future browser-based authentication."""

import re
from typing import Literal

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

from app.core.config import BACKEND_ENV_FILE


_COOKIE_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_COOKIE_PATH = re.compile(r"^/[\x21-\x3A\x3C-\x7E]*$")


class AuthConfigurationError(RuntimeError):
    """Raised with field names only when auth settings cannot be loaded."""


class AuthSettings(BaseSettings):
    """Authentication settings sourced from APP_ENV and AUTH_* variables."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        populate_by_name=True,
    )

    app_env: str = Field(validation_alias="APP_ENV")
    session_cookie_name: str = Field(
        default="career_lens_session",
        validation_alias="AUTH_SESSION_COOKIE_NAME",
    )
    session_expire_minutes: int = Field(
        default=10080,
        ge=1,
        le=60 * 24 * 365,
        validation_alias="AUTH_SESSION_EXPIRE_MINUTES",
    )
    session_token_bytes: int = Field(
        default=32,
        ge=32,
        le=256,
        validation_alias="AUTH_SESSION_TOKEN_BYTES",
    )
    cookie_secure: bool = Field(
        default=False,
        validation_alias="AUTH_COOKIE_SECURE",
    )
    cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax",
        validation_alias="AUTH_COOKIE_SAMESITE",
    )
    cookie_path: str = Field(default="/", validation_alias="AUTH_COOKIE_PATH")
    password_min_length: int = Field(
        default=15,
        ge=15,
        le=128,
        validation_alias="AUTH_PASSWORD_MIN_LENGTH",
    )
    password_max_length: int = Field(
        default=128,
        ge=15,
        le=128,
        validation_alias="AUTH_PASSWORD_MAX_LENGTH",
    )

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("APP_ENV must be a non-empty string.")
        return value.strip().lower()

    @field_validator("session_cookie_name")
    @classmethod
    def validate_cookie_name(cls, value: str) -> str:
        if not _COOKIE_NAME.fullmatch(value):
            raise ValueError("Cookie name must be a valid HTTP token.")
        return value

    @field_validator("cookie_samesite", mode="before")
    @classmethod
    def normalize_samesite(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("SameSite must be lax, strict, or none.")
        return value.lower()

    @field_validator("cookie_path")
    @classmethod
    def validate_cookie_path(cls, value: str) -> str:
        if not _COOKIE_PATH.fullmatch(value):
            raise ValueError("Cookie path must be an absolute safe path.")
        return value

    @model_validator(mode="after")
    def validate_security_combinations(self) -> "AuthSettings":
        if self.password_min_length > self.password_max_length:
            raise ValueError("Password minimum cannot exceed the maximum.")
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("SameSite=None requires Secure cookies.")
        if self.app_env == "production" and not self.cookie_secure:
            raise ValueError("Production requires Secure session cookies.")
        if self.session_cookie_name.startswith("__Host-") and (
            not self.cookie_secure or self.cookie_path != "/"
        ):
            raise ValueError("__Host- cookies require Secure and Path=/.")
        return self


def get_auth_settings() -> AuthSettings:
    """Load settings lazily and report safe field names on invalid config."""
    try:
        return AuthSettings()
    except ValidationError as error:
        fields = sorted(
            {
                ".".join(str(part) for part in item.get("loc", ())) or "settings"
                for item in error.errors(
                    include_input=False,
                    include_context=False,
                    include_url=False,
                )
            }
        )
        raise AuthConfigurationError(
            "Authentication settings are invalid. Check: "
            f"{', '.join(fields) or 'settings'}. Values are hidden."
        ) from None
    except (SettingsError, ValueError):
        raise AuthConfigurationError(
            "Authentication settings could not be loaded. Check APP_ENV and AUTH_* names."
        ) from None
