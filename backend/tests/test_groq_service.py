"""Mocked Groq API and provider-selection tests; no network calls are made."""

import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import BaseModel, SecretStr

from app.ai import generation_provider
from app.ai.groq_service import GroqService, GroqServiceError, GroqSettings


class SmallOutput(BaseModel):
    answer: str


def settings(**overrides):
    values = {
        "api_key": SecretStr("synthetic-test-key"),
        "model": "openai/gpt-oss-120b",
        "max_completion_tokens": 512,
        "max_retries": 1,
    }
    values.update(overrides)
    return GroqSettings(_env_file=None, **values)


def response(content="{\"answer\":\"Synthetic answer\"}", finish="stop"):
    return {
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": {"prompt_tokens": 30, "completion_tokens": 12},
    }


def test_groq_request_uses_verified_https_json_and_returns_validated_content():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=response())

    service = GroqService(settings(), httpx.Client(transport=httpx.MockTransport(handler)))
    generated = service.generate_structured(
        system_prompt="synthetic system", prompt="synthetic user", concise_prompt="short",
        response_model=SmallOutput, temperature=0.2, num_predict=512,
    )

    assert generated.result.answer == "Synthetic answer"
    assert generated.diagnostics.completion_reason == "stop"
    assert generated.diagnostics.prompt_eval_count == 30
    assert str(seen[0].url) == "https://api.groq.com/openai/v1/chat/completions"
    assert seen[0].headers["Authorization"] == "Bearer synthetic-test-key"
    payload = json.loads(seen[0].content)
    assert payload["model"] == "openai/gpt-oss-120b"
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["strict"] is True
    assert payload["response_format"]["json_schema"]["schema"]["required"] == ["answer"]
    assert payload["reasoning_effort"] == "medium"
    assert payload["include_reasoning"] is False
    assert "reasoning_format" not in payload


@pytest.mark.parametrize(
    "status_code,headers,expected_code,expected_calls",
    [(400, {}, "provider_error", 1), (401, {}, "provider_error", 1), (403, {}, "provider_error", 1),
     (429, {}, "rate_limited", 1), (503, {}, "provider_error", 2)],
)
def test_provider_http_errors_fail_safely_without_exposing_response(status_code, headers, expected_code, expected_calls):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(status_code, headers=headers, text="synthetic-private-provider-detail")

    service = GroqService(settings(), httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(GroqServiceError) as raised:
        service.generate_structured(
            system_prompt="system", prompt="prompt", concise_prompt="short",
            response_model=SmallOutput, temperature=0.2, num_predict=512,
        )
    assert raised.value.diagnostic_code == expected_code
    assert "synthetic-private-provider-detail" not in str(raised.value)
    assert len(requests) == expected_calls


def test_rate_limit_retry_respects_retry_after_and_stays_bounded():
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="hidden")
        return httpx.Response(200, json=response())

    service = GroqService(settings(), httpx.Client(transport=httpx.MockTransport(handler)))
    result = service.generate_structured(
        system_prompt="system", prompt="prompt", concise_prompt="short",
        response_model=SmallOutput, temperature=0.2, num_predict=512,
    )
    assert result.result.answer == "Synthetic answer"
    assert len(attempts) == 2


@pytest.mark.parametrize(
    "body,finish,code",
    [("not-json", "stop", "invalid_json"),
     ('{"answer":"unfinished"}', "length", "truncated"),
     ('{"wrong":"field"}', "stop", "schema_mismatch")],
)
def test_invalid_and_truncated_output_is_retried_once_then_rejected(body, finish, code):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=response(body, finish))

    service = GroqService(settings(), httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(GroqServiceError) as raised:
        service.generate_structured(
            system_prompt="system", prompt="prompt", concise_prompt="short",
            response_model=SmallOutput, temperature=0.2, num_predict=512,
        )
    assert raised.value.diagnostic_code == code
    assert len(calls) == 2


def test_timeout_is_sanitized():
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ReadTimeout("synthetic timeout detail", request=request)

    service = GroqService(settings(max_retries=0), httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(GroqServiceError) as raised:
        service.generate_structured(
            system_prompt="system", prompt="prompt", concise_prompt="short",
            response_model=SmallOutput, temperature=0.2, num_predict=512,
        )
    assert raised.value.diagnostic_code == "timeout"
    assert "synthetic timeout detail" not in str(raised.value)
    assert len(calls) == 1


def test_provider_defaults_to_ollama_and_groq_requires_explicit_consent(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "groq")
    assert generation_provider.configured_provider() == "groq"
    assert generation_provider.create_guidance_service(False) is None

    constructed = []

    class FakeGroq:
        def __init__(self):
            constructed.append(True)

    monkeypatch.setattr(generation_provider, "GroqService", FakeGroq)
    assert generation_provider.create_guidance_service(True) is not None
    assert constructed == [True]

    monkeypatch.delenv("AI_PROVIDER")
    monkeypatch.setattr(
        generation_provider, "GenerationProviderSettings",
        lambda: SimpleNamespace(provider="ollama"),
    )
    monkeypatch.setattr(generation_provider, "OllamaService", lambda: "local")
    assert generation_provider.configured_provider() == "ollama"
    assert generation_provider.create_guidance_service(False) == "local"


def test_missing_groq_credentials_fail_closed(monkeypatch):
    service = GroqService(GroqSettings(_env_file=None, api_key=None), httpx.Client())
    with pytest.raises(GroqServiceError) as raised:
        service.generate_structured(
            system_prompt="system", prompt="prompt", concise_prompt="short",
            response_model=SmallOutput, temperature=0.2, num_predict=512,
        )
    assert raised.value.diagnostic_code == "configuration"
    assert "key" not in str(raised.value).casefold()


def test_groq_settings_read_documented_environment_names_and_mask_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-mask-check")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_TIMEOUT_SECONDS", "60")
    monkeypatch.setenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setenv("GROQ_MAX_COMPLETION_TOKENS", "1024")
    monkeypatch.setenv("GROQ_REASONING_EFFORT", "low")
    monkeypatch.setenv("GROQ_MAX_RETRIES", "0")
    settings_from_env = GroqSettings.from_environment()
    assert settings_from_env.model == "openai/gpt-oss-20b"
    assert settings_from_env.timeout_seconds == 60
    assert "synthetic-mask-check" not in repr(settings_from_env)


def test_insecure_groq_base_url_is_rejected(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("GROQ_BASE_URL", "http://unverified.invalid")
    with pytest.raises(GroqServiceError) as raised:
        GroqSettings.from_environment()
    assert raised.value.diagnostic_code == "configuration"
    assert "unverified.invalid" not in str(raised.value)


def test_recommendation_payload_excludes_free_text_and_personal_role_title():
    from app.services.recommendation_service import build_allowlisted_input

    match = SimpleNamespace(
        job_title="Candidate Rahul Sharma rahul@example.test Developer",
        overall_score=64.0,
        score_status="calculated",
        matched_required_skills=["Python"],
        missing_required_skills=["PostgreSQL"],
        matched_preferred_skills=[],
        missing_preferred_skills=["Docker"],
    )
    data = build_allowlisted_input(match, {"relevant_strengths": [], "suggested_learning_order": []})
    rendered = json.dumps(data)
    assert data["role_category"] == "software_engineering"
    assert "Candidate Rahul" not in rendered
    assert "rahul@example.test" not in rendered
    assert "resume_text" not in rendered and "job_description" not in rendered
