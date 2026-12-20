"""Validated configuration for process-local request rate limits."""

import base64
import binascii
import secrets
from dataclasses import dataclass, field
from functools import lru_cache

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

from app.core.config import BACKEND_ENV_FILE


class RateLimitConfigurationError(RuntimeError):
    """Raised when rate limiting settings are invalid, without echoing values."""


@dataclass(frozen=True)
class RateLimitSettings:
    """Rate policies plus a private key used to pseudonymize identities."""

    hash_key: bytes = field(repr=False)
    max_identities: int
    login_ip_max: int
    login_ip_window: int
    login_account_max: int
    login_account_window: int
    registration_ip_max: int
    registration_ip_window: int
    csrf_ip_max: int
    csrf_ip_window: int
    resume_ip_max: int
    resume_ip_window: int
    read_ip_max: int
    read_ip_window: int
    recommendation_ip_max: int
    recommendation_ip_window: int
    interview_ip_max: int
    interview_ip_window: int


_PROCESS_HASH_KEY = secrets.token_bytes(32)


class _RateLimitEnvironment(BaseSettings):
    """Environment-backed rate policies with validated positive bounds."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    hash_key: SecretStr | None = Field(
        default=None,
        validation_alias="RATE_LIMIT_HASH_KEY",
    )
    max_identities: int = Field(
        default=10_000,
        ge=100,
        le=1_000_000,
        validation_alias="RATE_LIMIT_MAX_IDENTITIES",
    )
    login_ip_max: int = Field(
        default=10, ge=1, le=10_000, validation_alias="RATE_LIMIT_LOGIN_IP_MAX"
    )
    login_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS",
    )
    login_account_max: int = Field(
        default=5, ge=1, le=10_000, validation_alias="RATE_LIMIT_LOGIN_ACCOUNT_MAX"
    )
    login_account_window: int = Field(
        default=300,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_LOGIN_ACCOUNT_WINDOW_SECONDS",
    )
    registration_ip_max: int = Field(
        default=3,
        ge=1,
        le=10_000,
        validation_alias="RATE_LIMIT_REGISTRATION_IP_MAX",
    )
    registration_ip_window: int = Field(
        default=600,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_REGISTRATION_IP_WINDOW_SECONDS",
    )
    csrf_ip_max: int = Field(
        default=60, ge=1, le=10_000, validation_alias="RATE_LIMIT_CSRF_IP_MAX"
    )
    csrf_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_CSRF_IP_WINDOW_SECONDS",
    )
    resume_ip_max: int = Field(
        default=10, ge=1, le=10_000, validation_alias="RATE_LIMIT_RESUME_IP_MAX"
    )
    resume_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_RESUME_IP_WINDOW_SECONDS",
    )
    read_ip_max: int = Field(
        default=60, ge=1, le=10_000, validation_alias="RATE_LIMIT_READ_IP_MAX"
    )
    read_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_READ_IP_WINDOW_SECONDS",
    )
    recommendation_ip_max: int = Field(
        default=5,
        ge=1,
        le=10_000,
        validation_alias="RATE_LIMIT_RECOMMENDATION_IP_MAX",
    )
    recommendation_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_RECOMMENDATION_IP_WINDOW_SECONDS",
    )
    interview_ip_max: int = Field(
        default=5, ge=1, le=10_000, validation_alias="RATE_LIMIT_INTERVIEW_IP_MAX"
    )
    interview_ip_window: int = Field(
        default=60,
        ge=1,
        le=86_400,
        validation_alias="RATE_LIMIT_INTERVIEW_IP_WINDOW_SECONDS",
    )

    @field_validator("hash_key", mode="before")
    @classmethod
    def validate_hash_key(cls, value: object) -> object:
        if isinstance(value, str):
            allowed_characters = (
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
            )
            if not value or any(char not in allowed_characters for char in value):
                raise ValueError("RATE_LIMIT_HASH_KEY must be unpadded Base64URL.")
            try:
                decoded = base64.b64decode(
                    value + "=" * (-len(value) % 4),
                    altchars=b"-_",
                    validate=True,
                )
            except (binascii.Error, ValueError):
                raise ValueError("RATE_LIMIT_HASH_KEY encoding is invalid.") from None
            canonical = base64.urlsafe_b64encode(decoded).rstrip(b"=").decode("ascii")
            if len(decoded) < 32 or canonical != value:
                raise ValueError("RATE_LIMIT_HASH_KEY must contain at least 32 random bytes.")
        return value


@lru_cache(maxsize=1)
def get_rate_limit_settings() -> RateLimitSettings:
    """Load validated policies; an ephemeral independent key is safe locally."""
    try:
        configured = _RateLimitEnvironment()
        if configured.hash_key is None:
            hash_key = _PROCESS_HASH_KEY
        else:
            encoded = configured.hash_key.get_secret_value()
            hash_key = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        return RateLimitSettings(
            hash_key=hash_key,
            max_identities=configured.max_identities,
            login_ip_max=configured.login_ip_max,
            login_ip_window=configured.login_ip_window,
            login_account_max=configured.login_account_max,
            login_account_window=configured.login_account_window,
            registration_ip_max=configured.registration_ip_max,
            registration_ip_window=configured.registration_ip_window,
            csrf_ip_max=configured.csrf_ip_max,
            csrf_ip_window=configured.csrf_ip_window,
            resume_ip_max=configured.resume_ip_max,
            resume_ip_window=configured.resume_ip_window,
            read_ip_max=configured.read_ip_max,
            read_ip_window=configured.read_ip_window,
            recommendation_ip_max=configured.recommendation_ip_max,
            recommendation_ip_window=configured.recommendation_ip_window,
            interview_ip_max=configured.interview_ip_max,
            interview_ip_window=configured.interview_ip_window,
        )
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
        raise RateLimitConfigurationError(
            "Rate limit configuration is invalid. Check: "
            f"{', '.join(fields) or 'settings'}. Values are hidden."
        ) from None
    except (SettingsError, ValueError, binascii.Error):
        raise RateLimitConfigurationError(
            "Rate limit configuration could not be loaded. Check RATE_LIMIT_* settings."
        ) from None
