"""Select the configured guidance provider without silent provider switching."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from pydantic import BaseModel

from app.ai.groq_service import GroqService, GroqServiceError
from app.ai.ollama_service import (
    OllamaService,
    RecommendationGeneration,
    StructuredGeneration,
)

BACKEND_ROOT = Path(__file__).resolve().parents[2]


class GenerationProviderSettings(BaseSettings):
    """Read the AI provider from process environment or the standard backend dotenv."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8",
        extra="ignore", case_sensitive=False, populate_by_name=True,
    )
    provider: str = Field(default="ollama", validation_alias="AI_PROVIDER")


class GuidanceGenerationService(Protocol):
    """Small provider-independent contract used by recommendation and interview code."""

    provider_source: str
    settings: Any

    def generate(self, data: dict[str, Any]) -> RecommendationGeneration: ...

    def generate_structured(
        self, *, system_prompt: str, prompt: str, concise_prompt: str,
        response_model: type[BaseModel], temperature: float, num_predict: int,
        validator: Any = None, on_validation_error: Any = None,
        retry_prompt_builder: Any = None,
    ) -> StructuredGeneration: ...


def configured_provider() -> str:
    """Return the selected provider name; Ollama remains the default."""
    value = GenerationProviderSettings().provider.strip().casefold()
    return value if value in {"ollama", "groq", "rule_based"} else "invalid"


def create_guidance_service(external_ai_consent: bool = False) -> GuidanceGenerationService | None:
    """Build the selected provider only; external calls require per-action consent."""
    provider = configured_provider()
    if provider == "ollama":
        return OllamaService()
    if provider == "groq":
        if not external_ai_consent:
            return None
        return GroqService()
    return None


def selected_model(external_ai_consent: bool = False) -> str:
    """Return a safe display model label without exposing configuration secrets."""
    provider = configured_provider()
    if provider == "groq" and external_ai_consent:
        try:
            return GroqService().settings.model
        except GroqServiceError:
            return "unavailable"
    if provider == "groq":
        return "external consent required"
    if provider == "rule_based":
        return "rule-based"
    return "qwen2.5:1.5b"
