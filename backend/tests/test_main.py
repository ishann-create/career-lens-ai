import asyncio

import httpx

import app.main as main_module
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


def test_liveness_does_not_open_database(monkeypatch):
    monkeypatch.setattr(
        main_module, "get_engine",
        lambda: (_ for _ in ()).throw(AssertionError("liveness queried the database")),
    )
    assert get_response("/health").json() == {"status": "healthy"}


def test_readiness_checks_database_and_returns_no_store(monkeypatch):
    class Result:
        def scalar_one(self):
            return 1

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, _statement):
            return Result()

    class Engine:
        def connect(self):
            return Connection()

    monkeypatch.setattr(main_module, "validate_production_configuration", lambda: None)
    monkeypatch.setattr(main_module, "get_engine", lambda: Engine())
    response = get_response("/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert response.headers["cache-control"] == "no-store"


def test_readiness_failure_is_sanitized(monkeypatch):
    def fail_readiness():
        raise RuntimeError("synthetic private database detail")

    monkeypatch.setattr(main_module, "validate_production_configuration", fail_readiness)
    response = get_response("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert "synthetic private database detail" not in response.text
    assert response.headers["cache-control"] == "no-store"
