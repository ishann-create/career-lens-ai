"""Validated settings for signed CSRF tokens."""

import base64
import binascii
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.exceptions import SettingsError

from app.core.config import BACKEND_ENV_FILE


_HEADER_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_SECRET_ENCODING = re.compile(r"^[A-Za-z0-9_-]+$")
_DEFAULT_ORIGINS = (
    "http://localhost:5173,"
    "http://127.0.0.1:5173,"
    "http://localhost:8000,"
    "http://127.0.0.1:8000"
)


class CsrfConfigurationError(RuntimeError):
    """Raised with safe configuration field names only."""


@dataclass(frozen=True)
class CsrfSettings:
    """CSRF settings with signing bytes excluded from object repr output."""

    secret_key: bytes = field(repr=False)
    cookie_name: str
    header_name: str
    token_ttl_seconds: int
    trusted_origins: frozenset[str]


class _CsrfEnvironment(BaseSettings):
    """Environment-backed values; secret decoding happens after validation."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    secret_key: SecretStr = Field(validation_alias="CSRF_SECRET_KEY")
    cookie_name: str = Field(
        default="career_lens_csrf",
        validation_alias="CSRF_COOKIE_NAME",
    )
    header_name: str = Field(
        default="X-CSRF-Token",
        validation_alias="CSRF_HEADER_NAME",
    )
    token_ttl_seconds: int = Field(
        default=3600,
        ge=60,
        le=86400,
        validation_alias="CSRF_TOKEN_TTL_SECONDS",
    )
    trusted_origins_csv: str = Field(
        default=_DEFAULT_ORIGINS,
        validation_alias="CSRF_TRUSTED_ORIGINS",
    )

    @field_validator("cookie_name", "header_name")
    @classmethod
    def validate_http_token(cls, value: str) -> str:
        if not _HEADER_NAME.fullmatch(value):
            raise ValueError("Must be a valid HTTP token name.")
        return value

    @field_validator("trusted_origins_csv")
    @classmethod
    def validate_trusted_origins(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("At least one trusted origin is required.")
        for origin in origins:
            if origin == "null" or "*" in origin:
                raise ValueError("Trusted origins must be explicit HTTP origins.")
            try:
                parsed = urlsplit(origin)
                _ = parsed.port
            except ValueError:
                raise ValueError("Trusted origin is invalid.") from None
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.path not in {"", "/"}
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError("Trusted origins must contain only scheme and host.")
        return ",".join(origins)


def _canonical_origin(value: str) -> str:
    """Normalize an explicit origin without accepting paths or credentials."""
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        raise ValueError("Origin is invalid.") from None
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Origin is invalid.")
    hostname = parsed.hostname.lower()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    default_port = (parsed.scheme == "http" and port == 80) or (
        parsed.scheme == "https" and port == 443
    )
    host = hostname if port is None or default_port else f"{hostname}:{port}"
    return f"{parsed.scheme.lower()}://{host}"


def _decode_secret(encoded: str) -> bytes:
    """Decode unpadded Base64URL and require at least 256 bits of key material."""
    if not _SECRET_ENCODING.fullmatch(encoded):
        raise ValueError("Secret must use unpadded Base64URL encoding.")
    try:
        decoded = base64.b64decode(
            encoded + "=" * (-len(encoded) % 4),
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError):
        raise ValueError("Secret encoding is invalid.") from None
    if len(decoded) < 32:
        raise ValueError("Secret must contain at least 32 random bytes.")
    if base64.urlsafe_b64encode(decoded).rstrip(b"=").decode("ascii") != encoded:
        raise ValueError("Secret encoding is not canonical.")
    return decoded


def get_csrf_settings() -> CsrfSettings:
    """Load CSRF configuration without exposing input values or secret data."""
    try:
        environment = _CsrfEnvironment()
        secret_key = _decode_secret(environment.secret_key.get_secret_value())
        origins = frozenset(
            _canonical_origin(item)
            for item in environment.trusted_origins_csv.split(",")
        )
        return CsrfSettings(
            secret_key=secret_key,
            cookie_name=environment.cookie_name,
            header_name=environment.header_name,
            token_ttl_seconds=environment.token_ttl_seconds,
            trusted_origins=origins,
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
        raise CsrfConfigurationError(
            "CSRF configuration is invalid. Check: "
            f"{', '.join(fields) or 'settings'}. Values are hidden."
        ) from None
    except (SettingsError, ValueError, binascii.Error):
        raise CsrfConfigurationError(
            "CSRF configuration could not be loaded. Check CSRF_* settings."
        ) from None
