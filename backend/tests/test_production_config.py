"""Production startup configuration checks use synthetic settings only."""

from types import SimpleNamespace

import pytest

from app.core import production_config
from app.core.production_config import ProductionConfigurationError


def _configure_safe_production(monkeypatch, tmp_path):
    model_path = tmp_path / "model.onnx"
    tokenizer_path = tmp_path / "tokenizer.json"
    model_path.write_bytes(b"synthetic ONNX model")
    tokenizer_path.write_text("synthetic tokenizer", encoding="utf-8")
    origins = frozenset({"https://app.example.test"})

    values = {
        "APP_ENV": "production",
        "CORS_ALLOWED_ORIGINS": "https://app.example.test",
        "CSRF_TRUSTED_ORIGINS": "https://app.example.test",
        "RATE_LIMIT_HASH_KEY": "synthetic-only-key",
    }
    monkeypatch.setattr(production_config, "_setting", lambda name: values.get(name))
    monkeypatch.setattr(
        production_config, "get_auth_settings",
        lambda: SimpleNamespace(cookie_secure=True),
    )
    monkeypatch.setattr(
        production_config, "get_csrf_settings",
        lambda: SimpleNamespace(trusted_origins=origins),
    )
    monkeypatch.setattr(
        production_config, "get_database_settings",
        lambda: SimpleNamespace(app_env="production", db_sslrootcert=None),
    )
    monkeypatch.setattr(
        production_config, "create_database_url",
        lambda _settings: SimpleNamespace(
            host="synthetic.neon.tech", query={"sslmode": "verify-full"}
        ),
    )
    monkeypatch.setattr(production_config, "configured_provider", lambda: "groq")
    monkeypatch.setattr(
        production_config.GroqSettings,
        "from_environment",
        classmethod(lambda _class: SimpleNamespace()),
    )
    monkeypatch.setattr(
        production_config,
        "get_embedding_settings",
        lambda: SimpleNamespace(
            provider="onnxruntime", device="cpu", local_files_only=True,
            onnx_model_path=str(model_path), onnx_tokenizer_path=str(tokenizer_path),
        ),
    )
    monkeypatch.setattr(production_config, "get_rate_limit_settings", lambda: object())
    return values


def test_production_configuration_accepts_safe_synthetic_settings(monkeypatch, tmp_path):
    _configure_safe_production(monkeypatch, tmp_path)

    production_config.validate_production_configuration()


@pytest.mark.parametrize(
    "setting,value",
    [
        ("CORS_ALLOWED_ORIGINS", "http://app.example.test"),
        ("CSRF_TRUSTED_ORIGINS", "https://app.example.test,http://api.example.test"),
    ],
)
def test_production_configuration_rejects_insecure_browser_origins(
    monkeypatch, tmp_path, setting, value,
):
    values = _configure_safe_production(monkeypatch, tmp_path)
    values[setting] = value

    with pytest.raises(ProductionConfigurationError) as error:
        production_config.validate_production_configuration()

    assert str(error.value) == (
        "Production configuration is missing, insecure, or incomplete. "
        "Check the documented production settings."
    )


def test_development_configuration_validation_is_a_no_op(monkeypatch):
    monkeypatch.setattr(
        production_config, "_setting", lambda name: "development" if name == "APP_ENV" else None
    )
    monkeypatch.setattr(
        production_config, "get_database_settings",
        lambda: pytest.fail("Development validation must not load database settings."),
    )

    production_config.validate_production_configuration()
