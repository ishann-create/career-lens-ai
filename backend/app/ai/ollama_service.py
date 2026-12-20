"""Reusable, bounded local Ollama client with structured response validation."""

from __future__ import annotations

import os
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Type

from ollama import Client
from pydantic import BaseModel, ValidationError

from app.ai.prompts import SYSTEM_PROMPT, build_recommendation_prompt
from app.schemas.recommendation import GeneratedRecommendation


class OllamaServiceError(RuntimeError):
    """Safe service failure; details are intentionally not exposed to users."""

    def __init__(self, message: str, *, diagnostic_code: str = "ollama_error",
                 diagnostics: "StructuredGenerationDiagnostics | None" = None) -> None:
        super().__init__(message)
        self.diagnostic_code = diagnostic_code
        self.diagnostics = diagnostics


@dataclass(frozen=True)
class OllamaSettings:
    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5:1.5b"
    temperature: float = 0.2
    num_predict: int = 1024
    num_ctx: int = 4096
    timeout_seconds: float = 120.0
    max_retries: int = 1
    max_concurrent_requests: int = 1

    @classmethod
    def from_environment(cls) -> "OllamaSettings":
        """Load validated, bounded local inference settings from environment."""
        try:
            settings = cls(
                base_url=os.getenv("OLLAMA_BASE_URL", cls.base_url),
                model=os.getenv("OLLAMA_MODEL", cls.model),
                temperature=float(os.getenv("OLLAMA_TEMPERATURE", str(cls.temperature))),
                num_predict=int(os.getenv("OLLAMA_NUM_PREDICT", str(cls.num_predict))),
                num_ctx=int(os.getenv("OLLAMA_NUM_CTX", str(cls.num_ctx))),
                timeout_seconds=float(os.getenv("OLLAMA_TIMEOUT_SECONDS", str(cls.timeout_seconds))),
                max_retries=int(os.getenv("OLLAMA_MAX_RETRIES", str(cls.max_retries))),
                max_concurrent_requests=int(os.getenv("OLLAMA_MAX_CONCURRENT_REQUESTS", str(cls.max_concurrent_requests))),
            )
        except (TypeError, ValueError) as error:
            raise OllamaServiceError("Ollama configuration is invalid.") from error
        if (not settings.base_url.startswith(("http://", "https://")) or not settings.model
                or not 0 <= settings.temperature <= 2 or not 32 <= settings.num_predict <= 4096
                or not 512 <= settings.num_ctx <= 32768 or not 1 <= settings.timeout_seconds <= 600
                or not 0 <= settings.max_retries <= 1 or not 1 <= settings.max_concurrent_requests <= 4):
            raise OllamaServiceError("Ollama configuration is outside supported limits.")
        return settings


@dataclass(frozen=True)
class RecommendationGeneration:
    recommendation: GeneratedRecommendation
    duration_seconds: float


@dataclass(frozen=True)
class StructuredGeneration:
    """Validated structured output returned by the shared Ollama client."""

    result: Any
    duration_seconds: float
    diagnostics: "StructuredGenerationDiagnostics" = field(default_factory=lambda: StructuredGenerationDiagnostics())


@dataclass(frozen=True)
class StructuredGenerationDiagnostics:
    """Safe generation-stage data; never stores prompts or generated text."""

    attempts: int = 0
    completion_reason: str | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None
    json_parsing_status: str = "not_started"
    schema_validation_status: str = "not_started"
    question_validation_status: str = "not_started"
    failure_code: str | None = None
    exception_class: str | None = None
    duration_seconds: float | None = None


class OllamaService:
    """Synchronous Ollama client; API callers run it in FastAPI's worker pool."""

    provider_source = "ollama"

    _semaphore_lock = threading.Lock()
    _semaphores: dict[int, threading.BoundedSemaphore] = {}

    def __init__(self, settings: OllamaSettings | None = None, client: Any | None = None) -> None:
        self.settings = settings or OllamaSettings.from_environment()
        self._injected_client = client is not None
        self._client = client or Client(host=self.settings.base_url, timeout=self.settings.timeout_seconds)
        with self._semaphore_lock:
            self._slots = self._semaphores.setdefault(
                self.settings.max_concurrent_requests,
                threading.BoundedSemaphore(self.settings.max_concurrent_requests),
            )

    def health(self) -> dict[str, Any]:
        """Return availability without exposing endpoint internals or exceptions."""
        try:
            models = self._client.list()
        except Exception:
            return {"available": False, "configured_model": self.settings.model,
                    "model_available": False, "ready": False}
        entries = getattr(models, "models", None)
        if entries is None and isinstance(models, dict):
            entries = models.get("models", [])
        names = {str(getattr(item, "model", None) or getattr(item, "name", None)
                     or (item.get("model") or item.get("name") if isinstance(item, dict) else ""))
                 for item in entries or []}
        found = self.settings.model in names or any(
            name.split(":", 1)[0] == self.settings.model.split(":", 1)[0]
            and name.rsplit(":", 1)[-1] == self.settings.model.rsplit(":", 1)[-1]
            for name in names
        )
        return {"available": True, "configured_model": self.settings.model,
                "model_available": found, "ready": found}

    def generate(self, data: dict[str, Any]) -> RecommendationGeneration:
        """Generate schema-constrained advice with at most one bounded retry."""
        deadline = time.monotonic() + self.settings.timeout_seconds
        if not self._slots.acquire(timeout=self.settings.timeout_seconds):
            raise OllamaServiceError("The recommendation service is busy.")
        try:
            return self._generate_locked(data, deadline)
        finally:
            self._slots.release()

    def generate_structured(
        self,
        *,
        system_prompt: str,
        prompt: str,
        concise_prompt: str,
        response_model: Type[BaseModel],
        temperature: float,
        num_predict: int,
        validator: Callable[[BaseModel], Any] | None = None,
        on_validation_error: Callable[[int, ValueError], None] | None = None,
        retry_prompt_builder: Callable[[int, ValueError], str] | None = None,
    ) -> StructuredGeneration:
        """Generate any bounded Pydantic response using the shared local model slot."""
        if not 0 <= temperature <= 2 or not 32 <= num_predict <= self.settings.num_predict:
            raise OllamaServiceError("The structured generation settings are invalid.")
        deadline = time.monotonic() + self.settings.timeout_seconds
        if not self._slots.acquire(timeout=self.settings.timeout_seconds):
            raise OllamaServiceError(
                "The structured generation service is busy.", diagnostic_code="timeout",
                diagnostics=StructuredGenerationDiagnostics(
                    failure_code="timeout", exception_class="TimeoutError",
                ),
            )
        started = time.perf_counter()
        last_diagnostics = StructuredGenerationDiagnostics()
        last_validation_error: ValueError | None = None
        try:
            retry_limit = min(1, max(0, self.settings.max_retries))
            for attempt in range(retry_limit + 1):
                if time.monotonic() >= deadline:
                    diagnostics = StructuredGenerationDiagnostics(
                        attempts=attempt, failure_code="timeout", exception_class="TimeoutError",
                        duration_seconds=round(time.perf_counter() - started, 2),
                    )
                    raise OllamaServiceError(
                        "The structured generation request timed out.",
                        diagnostic_code="timeout", diagnostics=diagnostics,
                    )
                attempt_diagnostics = StructuredGenerationDiagnostics(attempts=attempt + 1)
                try:
                    user_message = concise_prompt if attempt else prompt
                    if attempt and last_validation_error is not None and retry_prompt_builder is not None:
                        user_message = retry_prompt_builder(attempt + 1, last_validation_error)
                    request_client = self._client if self._injected_client else Client(
                        host=self.settings.base_url,
                        timeout=max(0.1, deadline - time.monotonic()),
                    )
                    response = request_client.chat(
                        model=self.settings.model,
                        messages=[
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_message},
                        ],
                        format=response_model.model_json_schema(),
                        options={
                            "temperature": temperature,
                            # Keep the full output allowance on retry: a truncated first
                            # response cannot be repaired with an even smaller budget.
                            "num_predict": num_predict,
                            "num_ctx": self.settings.num_ctx,
                        },
                    )
                    message = getattr(response, "message", None)
                    content = getattr(message, "content", None) if message is not None else None
                    reason = getattr(response, "done_reason", None)
                    prompt_tokens = getattr(response, "prompt_eval_count", None)
                    output_tokens = getattr(response, "eval_count", None)
                    if isinstance(response, dict):
                        message = response.get("message", {})
                        content = message.get("content") if isinstance(message, dict) else None
                        reason = response.get("done_reason")
                        prompt_tokens = response.get("prompt_eval_count")
                        output_tokens = response.get("eval_count")
                    attempt_diagnostics = StructuredGenerationDiagnostics(
                        attempts=attempt + 1,
                        completion_reason=str(reason) if reason is not None else None,
                        prompt_eval_count=prompt_tokens,
                        eval_count=output_tokens,
                        duration_seconds=round(time.perf_counter() - started, 2),
                    )
                    if reason and str(reason).casefold() in {"length", "max_tokens", "limit"}:
                        last_diagnostics = StructuredGenerationDiagnostics(
                            **{**attempt_diagnostics.__dict__, "failure_code": "truncated",
                               "json_parsing_status": "not_started",
                               "schema_validation_status": "not_started",
                               "question_validation_status": "not_started"},
                        )
                        if attempt < retry_limit:
                            continue
                        break
                    if not isinstance(content, str) or not content.strip():
                        last_diagnostics = StructuredGenerationDiagnostics(
                            **{**attempt_diagnostics.__dict__, "failure_code": "empty_response",
                               "json_parsing_status": "failed"},
                        )
                        if attempt < retry_limit:
                            continue
                        break
                    try:
                        parsed_content = json.loads(content)
                    except json.JSONDecodeError as error:
                        last_diagnostics = StructuredGenerationDiagnostics(
                            **{**attempt_diagnostics.__dict__, "failure_code": "invalid_json",
                               "exception_class": type(error).__name__, "json_parsing_status": "failed"},
                        )
                        if attempt < retry_limit:
                            continue
                        break
                    attempt_diagnostics = StructuredGenerationDiagnostics(
                        **{**attempt_diagnostics.__dict__, "json_parsing_status": "passed"},
                    )
                    try:
                        result: BaseModel = response_model.model_validate(parsed_content)
                    except ValidationError as error:
                        last_diagnostics = StructuredGenerationDiagnostics(
                            **{**attempt_diagnostics.__dict__, "failure_code": "schema_mismatch",
                               "exception_class": type(error).__name__, "schema_validation_status": "failed"},
                        )
                        if attempt < retry_limit:
                            continue
                        break
                    attempt_diagnostics = StructuredGenerationDiagnostics(
                        **{**attempt_diagnostics.__dict__, "schema_validation_status": "passed"},
                    )
                    if validator is not None:
                        try:
                            result = validator(result)
                        except ValueError as error:
                            last_validation_error = error
                            if on_validation_error is not None:
                                on_validation_error(attempt + 1, error)
                            failure_code = getattr(error, "diagnostic_code", "question_validation_failed")
                            last_diagnostics = StructuredGenerationDiagnostics(
                                **{**attempt_diagnostics.__dict__, "failure_code": failure_code,
                                   "exception_class": type(error).__name__,
                                   "question_validation_status": "failed"},
                            )
                            if attempt < retry_limit:
                                continue
                            break
                        attempt_diagnostics = StructuredGenerationDiagnostics(
                            **{**attempt_diagnostics.__dict__, "question_validation_status": "passed"},
                        )
                    duration = round(time.perf_counter() - started, 2)
                    success_diagnostics = StructuredGenerationDiagnostics(
                        **{**attempt_diagnostics.__dict__, "duration_seconds": duration},
                    )
                    return StructuredGeneration(result, duration, success_diagnostics)
                except Exception as error:
                    class_name = type(error).__name__
                    lowered_name = class_name.casefold()
                    if "timeout" in lowered_name:
                        code = "timeout"
                    elif "connection" in lowered_name or "connect" in lowered_name:
                        code = "connection_failure"
                    elif getattr(error, "status_code", None) == 404:
                        code = "model_unavailable"
                    else:
                        code = "unexpected_internal_error"
                    diagnostics = StructuredGenerationDiagnostics(
                        attempts=attempt + 1, failure_code=code, exception_class=class_name,
                        duration_seconds=round(time.perf_counter() - started, 2),
                    )
                    raise OllamaServiceError(
                        "Ollama could not complete the structured request.",
                        diagnostic_code=code, diagnostics=diagnostics,
                    ) from error
            if last_diagnostics.failure_code is None:
                last_diagnostics = StructuredGenerationDiagnostics(
                    attempts=min(retry_limit + 1, last_diagnostics.attempts),
                    failure_code="invalid_output",
                    duration_seconds=round(time.perf_counter() - started, 2),
                )
            else:
                last_diagnostics = StructuredGenerationDiagnostics(
                    **{**last_diagnostics.__dict__,
                       "duration_seconds": round(time.perf_counter() - started, 2)},
                )
            raise OllamaServiceError(
                "Ollama returned invalid or incomplete structured output.",
                diagnostic_code=last_diagnostics.failure_code or "invalid_output",
                diagnostics=last_diagnostics,
            )
        finally:
            self._slots.release()

    def _generate_locked(self, data: dict[str, Any], deadline: float) -> RecommendationGeneration:
        started = time.perf_counter()
        last_error: Exception | None = None
        attempts = self.settings.max_retries + 1
        for attempt in range(attempts):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise OllamaServiceError("The recommendation request timed out.") from last_error
            prompt = build_recommendation_prompt(data, concise=attempt > 0)
            try:
                attempt_client = self._client if self._injected_client else Client(
                    host=self.settings.base_url, timeout=remaining
                )
                response = attempt_client.chat(
                    model=self.settings.model,
                    messages=[{"role": "system", "content": SYSTEM_PROMPT},
                              {"role": "user", "content": prompt}],
                    format=GeneratedRecommendation.model_json_schema(),
                    options={"temperature": self.settings.temperature,
                             "num_predict": max(32, self.settings.num_predict // (2 if attempt else 1)),
                             "num_ctx": self.settings.num_ctx},
                )
                message = getattr(response, "message", None)
                content = getattr(message, "content", None) if message is not None else None
                reason = getattr(response, "done_reason", None)
                if isinstance(response, dict):
                    message = response.get("message", {})
                    content = message.get("content") if isinstance(message, dict) else None
                    reason = response.get("done_reason")
                if not isinstance(content, str) or not content.strip():
                    raise OllamaServiceError("The model returned an empty response.")
                if reason and str(reason).casefold() in {"length", "max_tokens", "limit"}:
                    raise OllamaServiceError("The model response was truncated.")
                result = GeneratedRecommendation.model_validate_json(content)
                return RecommendationGeneration(result, round(time.perf_counter() - started, 2))
            except (ValidationError, OllamaServiceError, ValueError) as error:
                last_error = error
                if attempt + 1 >= attempts:
                    break
            except Exception as error:
                # Transport errors are not retried here: the library timeout already bounds them.
                raise OllamaServiceError("Ollama could not complete the request.") from error
        raise OllamaServiceError("Ollama returned an invalid or incomplete response.") from last_error
