"""API tests for rate-limit responses and early rejection behavior."""

import asyncio
from dataclasses import replace

import httpx
import pytest

from app.main import app
from app.security.rate_limiter import make_rate_limit_key, normalize_client_ip
from workspace_auth import configure_workspace_client


async def _get(path: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 12345))
    async with httpx.AsyncClient(
        transport=transport,
        base_url="http://testserver",
    ) as client:
        return await client.get(path, headers=headers)


def test_csrf_generation_returns_sanitized_429_and_cors_retry_header(
    monkeypatch,
    isolated_rate_limit_store,
    synthetic_rate_limit_settings,
    synthetic_csrf_environment,
):
    settings = replace(
        synthetic_rate_limit_settings,
        csrf_ip_max=1,
        csrf_ip_window=60,
    )
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: settings,
    )
    origin = "http://localhost:5173"

    first = asyncio.run(_get("/api/v1/auth/csrf", headers={"Origin": origin}))
    second = asyncio.run(_get("/api/v1/auth/csrf", headers={"Origin": origin}))

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json() == {"detail": "Too many requests. Please try again later."}
    assert int(second.headers["retry-after"]) > 0
    assert second.headers["cache-control"] == "no-store"
    assert "retry-after" in second.headers["access-control-expose-headers"].lower()


def test_forwarded_ip_header_cannot_bypass_csrf_endpoint_limit(
    monkeypatch,
    isolated_rate_limit_store,
    synthetic_rate_limit_settings,
    synthetic_csrf_environment,
):
    settings = replace(
        synthetic_rate_limit_settings,
        csrf_ip_max=1,
        csrf_ip_window=60,
    )
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: settings,
    )

    first = asyncio.run(
        _get("/api/v1/auth/csrf", headers={"X-Forwarded-For": "192.0.2.77"})
    )
    second = asyncio.run(
        _get("/api/v1/auth/csrf", headers={"X-Forwarded-For": "198.51.100.99"})
    )

    assert first.status_code == 200
    assert second.status_code == 429


def test_options_preflight_does_not_consume_csrf_generation_limit(
    monkeypatch,
    isolated_rate_limit_store,
    synthetic_rate_limit_settings,
    synthetic_csrf_environment,
):
    settings = replace(
        synthetic_rate_limit_settings,
        csrf_ip_max=1,
        csrf_ip_window=60,
    )
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: settings,
    )
    transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 12345))

    async def requests():
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await client.get("/api/v1/auth/csrf")
            preflight = await client.options(
                "/api/v1/auth/login",
                headers={
                    "Origin": "http://localhost:5173",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type,x-csrf-token",
                },
            )
            after_preflight = await client.get("/api/v1/auth/csrf")
            return preflight, after_preflight

    preflight, after_preflight = asyncio.run(requests())
    assert preflight.status_code == 200
    assert after_preflight.status_code == 429


def test_health_endpoint_remains_available_with_rate_limit_state(
    isolated_rate_limit_store,
):
    isolated_rate_limit_store.consume("occupied", limit=1, window_seconds=60)
    transport = httpx.ASGITransport(app=app)

    async def get_health():
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.get("/health")

    response = asyncio.run(get_health())

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


@pytest.mark.parametrize(
    ("path", "scope", "handler_module", "limit_field"),
    [
        ("/api/v1/matches/analyze", "resume_ip", "matches", "resume_ip_max"),
        (
            "/api/v1/recommendations/analyze",
            "recommendation_ip",
            "recommendations",
            "recommendation_ip_max",
        ),
        (
            "/api/v1/interviews/generate",
            "interview_ip",
            "interviews",
            "interview_ip_max",
        ),
    ],
)
def test_exhausted_expensive_endpoint_limit_rejects_before_route_handler(
    monkeypatch,
    isolated_rate_limit_store,
    authenticated_workspace,
    synthetic_rate_limit_settings,
    path,
    scope,
    handler_module,
    limit_field,
):
    settings = replace(synthetic_rate_limit_settings, **{limit_field: 1})
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: settings,
    )
    identity_key = make_rate_limit_key(
        scope,
        normalize_client_ip("192.0.2.1"),
        settings.hash_key,
    )
    assert isolated_rate_limit_store.consume(
        identity_key,
        limit=1,
        window_seconds=60,
    ).allowed

    async def fail_if_called(*_args, **_kwargs):
        pytest.fail("The expensive resume route ran after its limit was exhausted.")

    monkeypatch.setattr(
        f"app.api.{handler_module}.process_resume_upload",
        fail_if_called,
    )

    async def submit():
        transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 12345))
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            configure_workspace_client(client)
            return await client.post(
                path,
                files={"file": ("synthetic.pdf", b"synthetic", "application/pdf")},
                data={"job_description": "Synthetic job description long enough for validation."},
            )

    response = asyncio.run(submit())
    assert response.status_code == 429
    assert response.headers["cache-control"] == "no-store"


def test_authenticated_account_budget_rejects_before_route_handler(
    monkeypatch,
    isolated_rate_limit_store,
    authenticated_workspace,
    synthetic_rate_limit_settings,
):
    settings = replace(synthetic_rate_limit_settings, resume_ip_max=1)
    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: settings,
    )
    identity_key = make_rate_limit_key(
        "resume_ip_user",
        str(authenticated_workspace.id),
        settings.hash_key,
    )
    assert isolated_rate_limit_store.consume(
        identity_key,
        limit=1,
        window_seconds=60,
    ).allowed

    async def fail_if_called(*_args, **_kwargs):
        pytest.fail("The expensive resume route ran after the account limit was exhausted.")

    import app.api.matches as matches_api
    monkeypatch.setattr(matches_api, "process_resume_upload", fail_if_called)

    async def submit():
        transport = httpx.ASGITransport(app=app, client=("192.0.2.1", 12345))
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/matches/analyze",
                files={"file": ("synthetic.pdf", b"synthetic", "application/pdf")},
                data={"job_description": "Synthetic job description long enough for validation."},
            )

    response = asyncio.run(submit())
    assert response.status_code == 429
    assert response.json() == {"detail": "Too many requests. Please try again later."}
    assert int(response.headers["retry-after"]) > 0
