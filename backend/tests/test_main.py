import asyncio

import httpx

from app.main import app


def get_response(path: str) -> httpx.Response:
    """Call the ASGI app without Starlette's deprecated TestClient path."""

    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get(path)

    return asyncio.run(send_request())


def test_home():
    response = get_response("/")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Welcome to CareerLens AI",
        "version": "0.1.0"
    }


def test_health_check():
    response = get_response("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy"
    }
