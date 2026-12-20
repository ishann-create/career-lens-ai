"""Fail-closed checks for the supported production deployment shape."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

from app.ai.generation_provider import configured_provider
from app.ai.groq_service import GroqSettings
from app.ai.embedding_service import get_embedding_settings
from app.core.auth_config import get_auth_settings
from app.core.config import BACKEND_ENV_FILE, get_database_settings
from app.core.csrf_config import get_csrf_settings
from app.core.rate_limit_config import get_rate_limit_settings
from app.db.session import _is_neon_host, create_database_url


class ProductionConfigurationError(RuntimeError):
    """Sanitized error for unsafe or incomplete production configuration."""


def _setting(name: str) -> str | None:
    """Read an explicit setting without returning it in diagnostics."""
    value = os.getenv(name)
    if value is None:
        value = dotenv_values(BACKEND_ENV_FILE).get(name)
    return value


def _origins(value: str | None) -> set[str]:
    """Parse explicit browser origins, rejecting paths and non-HTTPS origins."""
    if not value:
        raise ProductionConfigurationError
    parsed_origins: set[str] = set()
    for item in value.split(","):
        origin = item.strip().rstrip("/")
        parsed = urlsplit(origin)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path
            or parsed.query
            or parsed.fragment
            or "*" in origin
        ):
            raise ProductionConfigurationError
        parsed_origins.add(origin.lower())
    if not parsed_origins:
        raise ProductionConfigurationError
    return parsed_origins


def validate_production_configuration() -> None:
    """Validate production security and local artifact settings without I/O.

    The function validates configuration and file presence only. It does not
    connect to PostgreSQL or contact Groq.
    """
    app_env = (_setting("APP_ENV") or "development").strip().lower()
    if app_env != "production":
        return

    try:
        cors_origins = _origins(_setting("CORS_ALLOWED_ORIGINS"))
        csrf_origins = _origins(_setting("CSRF_TRUSTED_ORIGINS"))
        if not cors_origins.issubset(csrf_origins):
            raise ProductionConfigurationError

        auth_settings = get_auth_settings()
        csrf_settings = get_csrf_settings()
        if not auth_settings.cookie_secure:
            raise ProductionConfigurationError
        if not csrf_settings.trusted_origins.issuperset(cors_origins):
            raise ProductionConfigurationError

        database_settings = get_database_settings()
        if database_settings.app_env.strip().lower() != "production":
            raise ProductionConfigurationError
        database_url = create_database_url(database_settings)
        if not _is_neon_host(database_url.host):
            raise ProductionConfigurationError
        sslmode = database_url.query.get("sslmode")
        if isinstance(sslmode, tuple):
            sslmode = sslmode[0] if len(sslmode) == 1 else None
        if sslmode != "verify-full":
            raise ProductionConfigurationError
        url_root_cert = database_url.query.get("sslrootcert")
        if isinstance(url_root_cert, tuple):
            url_root_cert = url_root_cert[0] if len(url_root_cert) == 1 else None
        root_cert = database_settings.db_sslrootcert or url_root_cert
        if root_cert and not Path(root_cert).is_file():
            raise ProductionConfigurationError

        if configured_provider() != "groq":
            raise ProductionConfigurationError
        GroqSettings.from_environment()

        embedding_settings = get_embedding_settings()
        if (
            embedding_settings.provider != "onnxruntime"
            or embedding_settings.device.casefold() != "cpu"
            or not embedding_settings.local_files_only
            or not Path(embedding_settings.onnx_model_path or "").is_file()
            or not Path(embedding_settings.onnx_tokenizer_path or "").is_file()
        ):
            raise ProductionConfigurationError

        # Force Pydantic validation of rate policies without exposing the key.
        if not (_setting("RATE_LIMIT_HASH_KEY") or "").strip():
            raise ProductionConfigurationError
        get_rate_limit_settings()
    except ProductionConfigurationError:
        raise ProductionConfigurationError(
            "Production configuration is missing, insecure, or incomplete. Check the documented production settings."
        ) from None
    except Exception:
        raise ProductionConfigurationError(
            "Production configuration is missing, insecure, or incomplete. Check the documented production settings."
        ) from None
