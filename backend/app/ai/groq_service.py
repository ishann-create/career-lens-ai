"""Small, bounded Groq client compatible with the local generation contract."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import threading
import time
from pathlib import Path
from typing import Any, Callable, Type

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.ai.ollama_service import (
    RecommendationGeneration,
    StructuredGeneration,
    StructuredGenerationDiagnostics,
)
from app.schemas.recommendation import GeneratedRecommendation


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class GroqServiceError(RuntimeError):
    """Sanitized external-provider failure; never contains request data."""

    def __init__(self, message: str, *, diagnostic_code: str = "groq_error",
                 diagnostics: StructuredGenerationDiagnostics | None = None) -> None:
        super().__init__(message)
        self.diagnostic_code = diagnostic_code
        self.diagnostics = diagnostics


class GroqSettings(BaseSettings):
    """Validated settings for Groq's OpenAI-compatible chat endpoint."""

    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env", env_file_encoding="utf-8",
        extra="ignore", case_sensitive=False, populate_by_name=True,
    )

    api_key: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY")
    model: str = Field(default="openai/gpt-oss-120b", validation_alias="GROQ_MODEL")
    base_url: str = Field(default="https://api.groq.com/openai/v1", validation_alias="GROQ_BASE_URL")
    timeout_seconds: float = Field(default=90, validation_alias="GROQ_TIMEOUT_SECONDS")
    max_completion_tokens: int = Field(default=2048, validation_alias="GROQ_MAX_COMPLETION_TOKENS")
    reasoning_effort: str = Field(default="medium", validation_alias="GROQ_REASONING_EFFORT")
    max_retries: int = Field(default=1, validation_alias="GROQ_MAX_RETRIES")

    @property
    def num_predict(self) -> int:
        return self.max_completion_tokens

    @property
    def num_ctx(self) -> int:
        return 16_384

    @property
    def temperature(self) -> float:
        return 0.2

    @classmethod
    def from_environment(cls) -> "GroqSettings":
        try:
            settings = cls()
        except Exception as error:
            raise GroqServiceError("Groq configuration is invalid.", diagnostic_code="configuration") from error
        if (
            settings.api_key is None
            or not settings.api_key.get_secret_value().strip()
            or not settings.base_url.startswith("https://")
            or not settings.model.strip()
            or not 1 <= settings.timeout_seconds <= 180
            or not 128 <= settings.max_completion_tokens <= 8192
            or settings.reasoning_effort not in {"low", "medium", "high"}
            or settings.max_retries not in {0, 1}
        ):
            raise GroqServiceError("Groq configuration is missing or outside supported limits.", diagnostic_code="configuration")
        return settings


class GroqService:
    """Groq structured-output client, intentionally compatible with OllamaService."""

    provider_source = "groq"
    _semaphore = threading.BoundedSemaphore(4)

    def __init__(self, settings: GroqSettings | None = None, client: Any | None = None) -> None:
        self.settings = settings or GroqSettings.from_environment()
        # Keep health checks and consent-only service construction network-free.
        # Injected clients are owned by the caller (and commonly used by tests).
        self._client = client

    def health(self) -> dict[str, Any]:
        """Report local configuration only; do not make a billable health call."""
        return {
            "available": self.settings.api_key is not None,
            "configured_model": self.settings.model,
            "model_available": self.settings.api_key is not None,
            "ready": self.settings.api_key is not None,
        }

    def generate(self, data: dict[str, Any]) -> RecommendationGeneration:
        result = self.generate_structured(
            system_prompt=(
                "Give concise, practical career recommendations using only the supplied, minimized "
                "skill and score data. Never claim personal experience or add unsupported skills. "
                "Return the requested JSON object only."
            ),
            prompt=json.dumps(data, ensure_ascii=True, separators=(",", ":")),
            concise_prompt=json.dumps(data, ensure_ascii=True, separators=(",", ":")),
            response_model=GeneratedRecommendation,
            temperature=0.2,
            num_predict=self.settings.max_completion_tokens,
        )
        return RecommendationGeneration(result.result, result.duration_seconds)

    def generate_structured(
        self, *, system_prompt: str, prompt: str, concise_prompt: str,
        response_model: Type[BaseModel], temperature: float,
        num_predict: int, validator: Callable[[BaseModel], Any] | None = None,
        on_validation_error: Callable[[int, ValueError], None] | None = None,
        retry_prompt_builder: Callable[[int, ValueError], str] | None = None,
    ) -> StructuredGeneration:
        """Call Groq with JSON mode, parse content, and validate using Pydantic."""
        if self.settings.api_key is None:
            raise GroqServiceError("Groq is not configured.", diagnostic_code="configuration")
        if not self._semaphore.acquire(timeout=self.settings.timeout_seconds):
            raise GroqServiceError("The generation service is busy.", diagnostic_code="timeout")
        started = time.perf_counter()
        deadline = started + self.settings.timeout_seconds
        last_failure = "invalid_output"
        last_validation_error: ValueError | None = None
        attempts = self.settings.max_retries + 1
        owns_client = self._client is None
        request_client: Any | None = None

        def failure_diagnostics(attempt: int, code: str, error: Exception) -> StructuredGenerationDiagnostics:
            return StructuredGenerationDiagnostics(
                attempts=attempt + 1,
                failure_code=code,
                exception_class=type(error).__name__,
                duration_seconds=round(time.perf_counter() - started, 2),
            )

        try:
            request_client = self._client or httpx.Client(timeout=self.settings.timeout_seconds)
            for attempt in range(attempts):
                if deadline <= time.perf_counter():
                    raise GroqServiceError(
                        "Groq request exceeded the configured time limit.",
                        diagnostic_code="timeout",
                        diagnostics=failure_diagnostics(attempt, "timeout", TimeoutError()),
                    )
                user_prompt = prompt if attempt == 0 else (
                    retry_prompt_builder(attempt + 1, last_validation_error)
                    if retry_prompt_builder and last_validation_error else concise_prompt
                )
                try:
                    response = request_client.post(
                        f"{self.settings.base_url.rstrip('/')}/chat/completions",
                        headers={"Authorization": f"Bearer {self.settings.api_key.get_secret_value()}",
                                 "Content-Type": "application/json"},
                        json={
                            "model": self.settings.model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "response_format": {
                                "type": "json_schema",
                                "json_schema": {
                                    "name": response_model.__name__.casefold(),
                                    "strict": True,
                                    "schema": _strict_json_schema(response_model),
                                },
                            },
                            "max_completion_tokens": min(num_predict, self.settings.max_completion_tokens),
                            "reasoning_effort": self.settings.reasoning_effort,
                            "include_reasoning": False,
                        },
                        timeout=max(0.1, deadline - time.perf_counter()),
                    )
                    response.raise_for_status()
                    body = response.json()
                    choices = body.get("choices") if isinstance(body, dict) else None
                    choice = choices[0] if isinstance(choices, list) and choices else None
                    message = choice.get("message") if isinstance(choice, dict) else None
                    content = message.get("content") if isinstance(message, dict) else None
                    reason = choice.get("finish_reason") if isinstance(choice, dict) else None
                    usage = body.get("usage", {}) if isinstance(body, dict) else {}
                    details = StructuredGenerationDiagnostics(
                        attempts=attempt + 1,
                        completion_reason=str(reason) if reason is not None else None,
                        prompt_eval_count=usage.get("prompt_tokens") if isinstance(usage, dict) else None,
                        eval_count=usage.get("completion_tokens") if isinstance(usage, dict) else None,
                    )
                    if reason == "length":
                        last_failure = "truncated"
                        continue
                    if not isinstance(content, str) or not content.strip():
                        last_failure = "empty_response"
                        continue
                    try:
                        parsed = json.loads(content)
                    except json.JSONDecodeError:
                        last_failure = "invalid_json"
                        continue
                    try:
                        result = response_model.model_validate(parsed)
                    except ValidationError:
                        last_failure = "schema_mismatch"
                        continue
                    if validator is not None:
                        try:
                            result = validator(result)
                        except ValueError as error:
                            last_validation_error = error
                            if on_validation_error:
                                on_validation_error(attempt + 1, error)
                            last_failure = getattr(error, "diagnostic_code", "question_validation_failed")
                            continue
                    diagnostic = StructuredGenerationDiagnostics(
                        **{**details.__dict__, "json_parsing_status": "passed",
                           "schema_validation_status": "passed",
                           "question_validation_status": "passed" if validator else "not_started",
                           "duration_seconds": round(time.perf_counter() - started, 2)},
                    )
                    return StructuredGeneration(result, diagnostic.duration_seconds or 0, diagnostic)
                except httpx.TimeoutException as error:
                    last_failure = "timeout"
                    if attempt + 1 >= attempts:
                        raise GroqServiceError(
                            "Groq request timed out.", diagnostic_code=last_failure,
                            diagnostics=failure_diagnostics(attempt, last_failure, error),
                        ) from error
                except httpx.HTTPStatusError as error:
                    status_code = error.response.status_code
                    last_failure = "rate_limited" if status_code == 429 else "provider_error"
                    if status_code not in {429, 500, 502, 503, 504} or attempt + 1 >= attempts:
                        raise GroqServiceError(
                            "Groq request was not completed.", diagnostic_code=last_failure,
                            diagnostics=failure_diagnostics(attempt, last_failure, error),
                        ) from error
                    retry_after = error.response.headers.get("Retry-After")
                    if status_code == 429 and retry_after is None:
                        raise GroqServiceError(
                            "Groq request was rate limited.", diagnostic_code=last_failure,
                            diagnostics=failure_diagnostics(attempt, last_failure, error),
                        ) from error
                    delay = 0.0
                    if retry_after:
                        try:
                            delay = max(0.0, float(retry_after))
                            if delay != delay or delay == float("inf"):
                                raise ValueError("invalid retry delay")
                        except ValueError:
                            try:
                                retry_at = parsedate_to_datetime(retry_after)
                                if retry_at.tzinfo is None:
                                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                                delay = max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
                            except (TypeError, ValueError, OverflowError):
                                raise GroqServiceError(
                                    "Groq retry timing was invalid.", diagnostic_code=last_failure,
                                    diagnostics=failure_diagnostics(attempt, last_failure, error),
                                ) from error
                    remaining = deadline - time.perf_counter()
                    if delay >= remaining:
                        raise GroqServiceError(
                            "Groq retry exceeds the configured time limit.", diagnostic_code=last_failure,
                            diagnostics=failure_diagnostics(attempt, last_failure, error),
                        ) from error
                    if delay:
                        time.sleep(delay)
                except httpx.RequestError as error:
                    raise GroqServiceError(
                        "Groq could not be reached.", diagnostic_code="connection_failure",
                        diagnostics=failure_diagnostics(attempt, "connection_failure", error),
                    ) from error
                except (ValueError, TypeError) as error:
                    # Invalid provider JSON and response shapes fail closed; never expose body text.
                    last_failure = "invalid_response"
                    if attempt + 1 >= attempts:
                        raise GroqServiceError(
                            "Groq returned an invalid response.", diagnostic_code=last_failure,
                            diagnostics=failure_diagnostics(attempt, last_failure, error),
                        ) from error
                except Exception as error:
                    raise GroqServiceError(
                        "Groq request failed unexpectedly.", diagnostic_code="provider_error",
                        diagnostics=failure_diagnostics(attempt, "provider_error", error),
                    ) from error
            raise GroqServiceError("Groq returned invalid or incomplete output.", diagnostic_code=last_failure,
                                   diagnostics=StructuredGenerationDiagnostics(
                                       attempts=attempts, failure_code=last_failure,
                                       duration_seconds=round(time.perf_counter() - started, 2)))
        finally:
            try:
                if owns_client and request_client is not None:
                    request_client.close()
            finally:
                self._semaphore.release()


def _strict_json_schema(response_model: Type[BaseModel]) -> dict[str, Any]:
    """Make Pydantic's optional properties explicit nullable fields for Groq strict mode."""
    schema = response_model.model_json_schema()

    def mark_objects(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and isinstance(node.get("properties"), dict):
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            for value in node.values():
                mark_objects(value)
        elif isinstance(node, list):
            for value in node:
                mark_objects(value)

    mark_objects(schema)
    return schema
