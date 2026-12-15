"""Reusable, bounded local Ollama client with structured response validation."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any

from ollama import Client
from pydantic import ValidationError

from app.ai.prompts import SYSTEM_PROMPT, build_recommendation_prompt
from app.schemas.recommendation import GeneratedRecommendation


class OllamaServiceError(RuntimeError):
    """Safe service failure; details are intentionally not exposed to users."""


@dataclass(frozen=True)
class OllamaSettings:
    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5:1.5b"
    temperature: float = 0.2
    num_predict: int = 768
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


class OllamaService:
    """Synchronous Ollama client; API callers run it in FastAPI's worker pool."""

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
