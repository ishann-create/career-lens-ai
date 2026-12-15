"""CORS behavior for the local frontend, tested without model calls."""

import asyncio

import httpx

from app.main import app


def send_request(method: str, path: str, **kwargs: object) -> httpx.Response:
    async def request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(request())


def test_localhost_origin_receives_cors_headers() -> None:
    response = send_request("GET", "/health", headers={"Origin": "http://localhost:5173"})

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_localhost_origin_preflight_allows_multipart_post() -> None:
    response = send_request(
        "OPTIONS",
        "/api/v1/matches/analyze",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].casefold()


def test_disallowed_origin_does_not_receive_permission() -> None:
    response = send_request("GET", "/health", headers={"Origin": "https://malicious.example"})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


def test_request_without_origin_still_works() -> None:
    response = send_request("GET", "/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_cors_defaults_are_explicit_local_frontend_origins(monkeypatch) -> None:
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    from app.main import get_cors_allowed_origins

    assert get_cors_allowed_origins() == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_cors_origins_can_be_configured_from_environment(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://app.example, https://admin.example/")
    from app.main import get_cors_allowed_origins

    assert get_cors_allowed_origins() == ["https://app.example", "https://admin.example"]
