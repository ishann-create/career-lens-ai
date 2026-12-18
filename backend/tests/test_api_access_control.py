"""Workspace access checks using isolated synthetic session records."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest

from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.main import app
from app.models import User, UserSession
from app.security import cookies
from app.security.csrf import generate_csrf_token
from app.security.csrf_dependencies import get_csrf_database
from app.security.dependencies import get_authenticated_db, get_current_user
from app.security.tokens import generate_session_token, hash_session_token


TRUSTED_ORIGIN = "http://localhost:5173"


class FakeSession:
    def __init__(self):
        self.sessions: dict[bytes, UserSession] = {}

    def scalar(self, statement):
        digest = next(
            value for value in statement.compile().params.values()
            if isinstance(value, bytes)
        )
        return self.sessions.get(digest)


@pytest.fixture
def access_context(monkeypatch, synthetic_rate_limit_settings):
    from app.security import rate_limit_dependencies

    settings = AuthSettings(_env_file=None, app_env="testing")
    csrf_settings = CsrfSettings(
        secret_key=b"A" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({TRUSTED_ORIGIN}),
    )
    session = FakeSession()
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: csrf_settings)
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: settings)
    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )
    previous = {
        dependency: app.dependency_overrides.get(dependency)
        for dependency in (get_authenticated_db, get_csrf_database)
    }

    def override_db():
        yield session

    app.dependency_overrides[get_authenticated_db] = override_db
    app.dependency_overrides[get_csrf_database] = override_db
    try:
        yield SimpleNamespace(session=session, auth=settings, csrf=csrf_settings)
    finally:
        for dependency, override in previous.items():
            if override is None:
                app.dependency_overrides.pop(dependency, None)
            else:
                app.dependency_overrides[dependency] = override


def add_active_session(context, *, active=True, revoked_at=None, expires_at=None):
    user = User(
        full_name="Synthetic Access User",
        email_normalized="access-test@example.com",
        password_hash="synthetic-hash",
        is_active=active,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    token = generate_session_token(settings=context.auth)
    record = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        created_at=datetime.now(UTC) - timedelta(minutes=1),
        expires_at=expires_at or datetime.now(UTC) + timedelta(hours=1),
        revoked_at=revoked_at,
    )
    record.user = user
    context.session.sessions[record.token_hash] = record
    return user, token


def make_client():
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://localhost")


@pytest.mark.parametrize(
    "method,path,files,data,json_body",
    [
        ("POST", "/api/v1/resumes/extract", {"file": ("resume.pdf", b"synthetic", "application/pdf")}, None, None),
        ("POST", "/api/v1/matches/analyze", {"file": ("resume.pdf", b"synthetic", "application/pdf")}, {"job_description": "Synthetic job description long enough for this test."}, None),
        ("POST", "/api/v1/recommendations/analyze", {"file": ("resume.pdf", b"synthetic", "application/pdf")}, {"job_description": "Synthetic job description long enough for this test."}, None),
        ("POST", "/api/v1/interviews/generate", {"file": ("resume.pdf", b"synthetic", "application/pdf")}, {"job_description": "Synthetic job description long enough for this test."}, None),
        ("POST", "/api/v1/embeddings/analyze", {"file": ("resume.pdf", b"synthetic", "application/pdf")}, None, None),
        ("POST", "/api/v1/jobs/analyze", None, None, {"job_description": "Synthetic job description long enough for this test."}),
        ("GET", "/api/v1/recommendations/health", None, None, None),
        ("GET", "/api/v1/database/health", None, None, None),
    ],
)
def test_anonymous_workspace_and_diagnostic_routes_return_generic_401(
    monkeypatch, access_context, method, path, files, data, json_body
):
    from app.api import database, embeddings, interviews, jobs, matches, recommendations, resumes

    def fail_if_called(*_args, **_kwargs):
        pytest.fail("An unauthenticated request reached protected business logic.")

    for module in (resumes, matches, recommendations, interviews, embeddings):
        monkeypatch.setattr(module, "process_resume_upload", fail_if_called)
    monkeypatch.setattr(matches, "analyze_resume_job_match", fail_if_called)
    monkeypatch.setattr(recommendations, "analyze_resume_job_match", fail_if_called)
    monkeypatch.setattr(recommendations, "generate_recommendations", fail_if_called)
    monkeypatch.setattr(interviews, "generate_interview_questions", fail_if_called)
    monkeypatch.setattr(embeddings, "generate_document_embedding", fail_if_called)
    monkeypatch.setattr(jobs, "analyze_job_description", fail_if_called)
    monkeypatch.setattr(database, "get_engine", fail_if_called)
    monkeypatch.setattr(recommendations, "OllamaService", fail_if_called)

    async def send():
        async with make_client() as client:
            return await client.request(
                method,
                path,
                files=files,
                data=data,
                json=json_body,
            )

    response = asyncio.run(send())
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert response.headers["cache-control"] == "no-store"
    assert "synthetic" not in response.text


@pytest.mark.parametrize(
    "case",
    ["missing", "malformed", "unknown", "expired", "revoked", "inactive"],
)
def test_invalid_session_is_rejected_before_csrf(case, access_context):
    cookie_token = "invalid-token-value"
    if case not in {"missing", "malformed"}:
        options = {}
        if case == "expired":
            options["expires_at"] = datetime.now(UTC) - timedelta(seconds=1)
        elif case == "revoked":
            options["revoked_at"] = datetime.now(UTC)
        elif case == "inactive":
            options["active"] = False
        if case == "unknown":
            cookie_token = generate_session_token(settings=access_context.auth)
        else:
            _user, cookie_token = add_active_session(access_context, **options)

    async def send():
        async with make_client() as client:
            if case != "missing":
                client.cookies.set(access_context.auth.session_cookie_name, cookie_token)
            return await client.post(
                "/api/v1/jobs/analyze",
                json={"job_description": "Synthetic job description long enough for this test."},
            )

    response = asyncio.run(send())
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}


def test_missing_cookie_returns_401_without_opening_database(
    monkeypatch,
    access_context,
):
    import app.security.dependencies as auth_dependencies

    app.dependency_overrides.pop(get_authenticated_db, None)

    def fail_if_database_is_requested():
        pytest.fail("A request without a session cookie should not open the database.")
        yield

    monkeypatch.setattr(auth_dependencies, "get_db", fail_if_database_is_requested)

    async def send():
        async with make_client() as client:
            return await client.post(
                "/api/v1/jobs/analyze",
                json={"job_description": "Synthetic job description long enough for this test."},
            )

    response = asyncio.run(send())
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}


@pytest.mark.parametrize("csrf_case", ["missing", "invalid", "cross_session"])
def test_authenticated_workspace_requests_require_session_bound_csrf(
    csrf_case,
    access_context,
):
    _user, session_token = add_active_session(access_context)
    csrf_token = None
    if csrf_case == "invalid":
        csrf_token = "invalid-csrf-token"
    elif csrf_case == "cross_session":
        _other_user, other_token = add_active_session(access_context)
        csrf_token = generate_csrf_token(
            session_token=other_token,
            settings=access_context.csrf,
        )

    async def send():
        async with make_client() as client:
            client.cookies.set(access_context.auth.session_cookie_name, session_token)
            if csrf_token is not None:
                client.cookies.set(access_context.csrf.cookie_name, csrf_token)
            headers = {"Origin": TRUSTED_ORIGIN}
            if csrf_case != "missing":
                headers[access_context.csrf.header_name] = csrf_token
            return await client.post(
                "/api/v1/jobs/analyze",
                json={"job_description": "Synthetic job description long enough for this test."},
                headers=headers,
            )

    response = asyncio.run(send())
    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed."}


def test_valid_session_and_bound_csrf_reach_workspace_handler(monkeypatch, access_context):
    import app.api.resumes as resumes_api

    _user, session_token = add_active_session(access_context)
    csrf_token = generate_csrf_token(
        session_token=session_token,
        settings=access_context.csrf,
    )
    parsed = SimpleNamespace(
        filename="synthetic.pdf",
        page_count=1,
        extracted_text="Synthetic Python resume text.",
        cleaned_text="Synthetic Python resume text.",
    )
    async def process_resume_upload(_file):
        return parsed

    monkeypatch.setattr(resumes_api, "process_resume_upload", process_resume_upload)
    monkeypatch.setattr(
        resumes_api,
        "extract_skills",
        lambda _text: {"skills": {}, "all_skills": [], "total_skills": 0},
    )

    async def send():
        async with make_client() as client:
            client.cookies.set(access_context.auth.session_cookie_name, session_token)
            client.cookies.set(access_context.csrf.cookie_name, csrf_token)
            return await client.post(
                "/api/v1/resumes/extract",
                files={"file": ("synthetic.pdf", b"synthetic upload", "application/pdf")},
                headers={
                    "Origin": TRUSTED_ORIGIN,
                    access_context.csrf.header_name: csrf_token,
                },
            )

    response = asyncio.run(send())
    assert response.status_code == 200, response.text
    assert response.json()["filename"] == "synthetic.pdf"


def test_public_health_and_cors_preflight_remain_available():
    async def send():
        async with make_client() as client:
            health = await client.get("/health")
            preflight = await client.options(
                "/api/v1/matches/analyze",
                headers={
                    "Origin": TRUSTED_ORIGIN,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type,x-csrf-token",
                },
            )
            return health, preflight

    health, preflight = asyncio.run(send())
    assert health.status_code == 200
    assert health.json() == {"status": "healthy"}
    assert preflight.status_code == 200
