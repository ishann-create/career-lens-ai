"""Opt-in PostgreSQL coverage for the real browser authentication lifecycle."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.main import app
from app.models import User, UserSession
from app.security.passwords import hash_password, verify_password
from app.security.tokens import generate_session_token, hash_session_token


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


TRUSTED_ORIGIN = "http://localhost:5173"
SYNTHETIC_PASSWORD = "Synthetic integration passphrase 2026!"


async def issue_csrf_token(client: httpx.AsyncClient) -> str:
    """Call the real CSRF endpoint and return its in-memory response token."""
    response = await client.get("/api/v1/auth/csrf")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    return response.json()["csrf_token"]


def request_headers(csrf_token: str) -> dict[str, str]:
    """Create the browser headers required by the real CSRF dependency."""
    return {
        "Origin": TRUSTED_ORIGIN,
        "X-CSRF-Token": csrf_token,
    }


def count_rows(database_session: Session, model: type) -> int:
    """Count a table within this test's guarded outer transaction."""
    return database_session.scalar(select(func.count()).select_from(model))


def add_session(
    database_session: Session,
    user: User,
    token: str,
    *,
    expires_at: datetime | None = None,
    revoked_at: datetime | None = None,
) -> UserSession:
    """Add a synthetic session row using the real token digest format."""
    created_at = datetime.now(UTC) - timedelta(minutes=5)
    session_row = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        created_at=created_at,
        expires_at=expires_at or datetime.now(UTC) + timedelta(minutes=30),
        revoked_at=revoked_at,
    )
    database_session.add(session_row)
    database_session.flush()
    return session_row


def test_registration_login_current_user_and_logout_lifecycle(
    auth_api_integration_context,
):
    """Exercise two independent sessions and revoke only the selected one."""
    context = auth_api_integration_context
    email = f"lifecycle-{uuid4().hex}@example.com"

    async def lifecycle():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as first_client:
            anonymous_csrf = await issue_csrf_token(first_client)
            registration = await first_client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "  Synthetic Lifecycle User  ",
                    "email": f"  {email.upper()}  ",
                    "password": SYNTHETIC_PASSWORD,
                },
                headers=request_headers(anonymous_csrf),
            )
            assert registration.status_code == 201
            public_fields = {"id", "full_name", "email", "created_at"}
            assert set(registration.json()) == public_fields
            assert registration.json()["email"] == email
            assert SYNTHETIC_PASSWORD not in registration.text
            assert "password_hash" not in registration.text
            assert "token_hash" not in registration.text

            user = context.database_session.scalar(
                select(User).where(User.email_normalized == email)
            )
            assert user is not None
            assert verify_password(SYNTHETIC_PASSWORD, user.password_hash)
            assert user.password_hash.startswith("$argon2id$")
            assert SYNTHETIC_PASSWORD not in user.password_hash
            assert count_rows(context.database_session, UserSession) == 0

            duplicate = await first_client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Synthetic Duplicate User",
                    "email": email.upper(),
                    "password": "Another synthetic passphrase 2026!",
                },
                headers=request_headers(anonymous_csrf),
            )
            assert duplicate.status_code == 409
            assert count_rows(context.database_session, User) == 1
            assert count_rows(context.database_session, UserSession) == 0

            login_csrf = await issue_csrf_token(first_client)
            login_response = await first_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": SYNTHETIC_PASSWORD},
                headers=request_headers(login_csrf),
            )
            assert login_response.status_code == 200
            assert set(login_response.json()) == public_fields
            assert SYNTHETIC_PASSWORD not in login_response.text
            assert user.password_hash not in login_response.text

            first_raw_token = first_client.cookies.get(
                context.auth_settings.session_cookie_name
            )
            assert first_raw_token
            first_session = context.database_session.scalar(
                select(UserSession).where(
                    UserSession.token_hash == hash_session_token(first_raw_token)
                )
            )
            assert first_session is not None
            assert first_session.user_id == user.id
            assert first_session.token_hash == hash_session_token(first_raw_token)
            assert len(first_session.token_hash) == 32
            assert first_raw_token.encode("ascii") not in first_session.token_hash
            assert first_session.revoked_at is None
            assert first_session.expires_at.tzinfo is not None
            remaining = first_session.expires_at - datetime.now(UTC)
            assert timedelta(minutes=29) < remaining <= timedelta(minutes=30)

            me_response = await first_client.get("/api/v1/auth/me")
            assert me_response.status_code == 200
            assert me_response.json()["id"] == str(user.id)
            assert me_response.json()["email"] == email
            assert user.password_hash not in me_response.text
            assert first_raw_token not in me_response.text
            assert count_rows(context.database_session, UserSession) == 1

            first_session_csrf = await issue_csrf_token(first_client)
            assert first_session_csrf != anonymous_csrf

            # An anonymous pre-login token cannot authorize this signed-in
            # session. Use an isolated browser so the active client's cookies
            # remain the exact values issued by the API.
            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as stale_csrf_client:
                stale_csrf_client.cookies.set(
                    context.auth_settings.session_cookie_name,
                    first_raw_token,
                    path=context.auth_settings.cookie_path,
                )
                stale_csrf_client.cookies.set(
                    context.csrf_settings.cookie_name,
                    anonymous_csrf,
                    path=context.auth_settings.cookie_path,
                )
                stale_csrf_logout = await stale_csrf_client.post(
                    "/api/v1/auth/logout",
                    headers=request_headers(anonymous_csrf),
                )
            assert stale_csrf_logout.status_code == 403
            assert first_session.revoked_at is None

            async with httpx.AsyncClient(
                transport=transport,
                base_url="http://testserver",
            ) as second_client:
                second_anonymous_csrf = await issue_csrf_token(second_client)
                second_login = await second_client.post(
                    "/api/v1/auth/login",
                    json={"email": email, "password": SYNTHETIC_PASSWORD},
                    headers=request_headers(second_anonymous_csrf),
                )
                assert second_login.status_code == 200
                second_raw_token = second_client.cookies.get(
                    context.auth_settings.session_cookie_name
                )
                assert second_raw_token
                assert second_raw_token != first_raw_token
                second_session = context.database_session.scalar(
                    select(UserSession).where(
                        UserSession.token_hash == hash_session_token(second_raw_token)
                    )
                )
                assert second_session is not None
                assert second_session.user_id == user.id
                assert second_session.token_hash != first_session.token_hash
                assert count_rows(context.database_session, UserSession) == 2

                unrelated_user = User(
                    full_name="Synthetic Unrelated Account",
                    email_normalized=f"unrelated-{uuid4().hex}@example.com",
                    password_hash="synthetic-hash-placeholder",
                    is_active=True,
                )
                context.database_session.add(unrelated_user)
                context.database_session.flush()
                unrelated_token = generate_session_token(
                    settings=context.auth_settings
                )
                unrelated_session = add_session(
                    context.database_session,
                    unrelated_user,
                    unrelated_token,
                )

                # Matching cookie/header values still fail when signed for
                # another session. Keep this probe out of the real second
                # client's cookie jar as well.
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                ) as cross_session_client:
                    cross_session_client.cookies.set(
                        context.auth_settings.session_cookie_name,
                        second_raw_token,
                        path=context.auth_settings.cookie_path,
                    )
                    cross_session_client.cookies.set(
                        context.csrf_settings.cookie_name,
                        first_session_csrf,
                        path=context.auth_settings.cookie_path,
                    )
                    cross_session_logout = await cross_session_client.post(
                        "/api/v1/auth/logout",
                        headers=request_headers(first_session_csrf),
                    )
                assert cross_session_logout.status_code == 403
                assert second_session.revoked_at is None

                # The correct authenticated token revokes only the first session.
                logout_started_at = datetime.now(UTC)
                first_logout = await first_client.post(
                    "/api/v1/auth/logout",
                    headers=request_headers(first_session_csrf),
                )
                logout_finished_at = datetime.now(UTC)
                assert first_logout.status_code == 204
                assert first_logout.content == b""
                assert first_raw_token not in first_logout.text
                deleted_cookies = first_logout.headers.get_list("set-cookie")
                assert any("career_lens_session=" in value for value in deleted_cookies)
                assert any("career_lens_csrf=" in value for value in deleted_cookies)

                context.database_session.refresh(first_session)
                context.database_session.refresh(second_session)
                assert first_session.revoked_at is not None
                assert first_session.revoked_at.tzinfo is not None
                assert first_session.revoked_at.utcoffset() is not None
                revoked_at_utc = first_session.revoked_at.astimezone(UTC)
                assert logout_started_at <= revoked_at_utc <= logout_finished_at
                assert first_session.created_at.astimezone(UTC) <= revoked_at_utc
                assert revoked_at_utc < first_session.expires_at.astimezone(UTC)
                assert second_session.revoked_at is None
                assert unrelated_session.revoked_at is None
                assert count_rows(context.database_session, UserSession) == 3
                second_me = await second_client.get("/api/v1/auth/me")
                assert second_me.status_code == 200
                assert second_me.json()["id"] == str(user.id)

                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                ) as unrelated_client:
                    unrelated_client.cookies.set(
                        context.auth_settings.session_cookie_name,
                        unrelated_token,
                    )
                    unrelated_me = await unrelated_client.get("/api/v1/auth/me")
                    assert unrelated_me.status_code == 200
                    assert unrelated_me.json()["id"] == str(unrelated_user.id)

                # A separate browser with the revoked auth cookie cannot access
                # /me, but may safely repeat logout with its anonymous CSRF token.
                revoked_at = first_session.revoked_at
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="http://testserver",
                ) as revoked_client:
                    revoked_client.cookies.set(
                        context.auth_settings.session_cookie_name,
                        first_raw_token,
                        path=context.auth_settings.cookie_path,
                    )
                    revoked_me = await revoked_client.get("/api/v1/auth/me")
                    assert revoked_me.status_code == 401
                    revoked_csrf = await issue_csrf_token(revoked_client)
                    revoked_logout = await revoked_client.post(
                        "/api/v1/auth/logout",
                        headers=request_headers(revoked_csrf),
                    )
                    assert revoked_logout.status_code == 204
                    assert revoked_logout.content == b""
                    context.database_session.refresh(first_session)
                    assert first_session.revoked_at == revoked_at

                # The original browser remains logged out and can also repeat
                # logout after receiving a fresh anonymous CSRF token.
                assert first_client.cookies.get(
                    context.auth_settings.session_cookie_name
                ) is None
                anonymous_retry_csrf = await issue_csrf_token(first_client)
                repeated_logout = await first_client.post(
                    "/api/v1/auth/logout",
                    headers=request_headers(anonymous_retry_csrf),
                )
                assert repeated_logout.status_code == 204
                assert repeated_logout.content == b""

                second_session_csrf = await issue_csrf_token(second_client)
                second_logout = await second_client.post(
                    "/api/v1/auth/logout",
                    headers=request_headers(second_session_csrf),
                )
                assert second_logout.status_code == 204
                context.database_session.refresh(second_session)
                assert second_session.revoked_at is not None

    asyncio.run(lifecycle())


def test_login_failures_and_inactive_accounts_create_no_sessions(
    auth_api_integration_context,
):
    context = auth_api_integration_context
    active_email = f"active-{uuid4().hex}@example.com"
    inactive_email = f"inactive-{uuid4().hex}@example.com"
    encoded_password = hash_password(
        SYNTHETIC_PASSWORD,
        settings=context.auth_settings,
    )
    active_user = User(
        full_name="Synthetic Active User",
        email_normalized=active_email,
        password_hash=encoded_password,
        is_active=True,
    )
    inactive_user = User(
        full_name="Synthetic Inactive User",
        email_normalized=inactive_email,
        password_hash=encoded_password,
        is_active=False,
    )
    context.database_session.add_all([active_user, inactive_user])
    context.database_session.flush()

    async def failed_logins():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            csrf = await issue_csrf_token(client)
            wrong_password = await client.post(
                "/api/v1/auth/login",
                json={"email": active_email, "password": "Wrong synthetic password!"},
                headers=request_headers(csrf),
            )
            inactive_login = await client.post(
                "/api/v1/auth/login",
                json={"email": inactive_email, "password": SYNTHETIC_PASSWORD},
                headers=request_headers(csrf),
            )
            unknown_login = await client.post(
                "/api/v1/auth/login",
                json={
                    "email": f"unknown-{uuid4().hex}@example.com",
                    "password": SYNTHETIC_PASSWORD,
                },
                headers=request_headers(csrf),
            )
            return wrong_password, inactive_login, unknown_login

    wrong_password, inactive_login, unknown_login = asyncio.run(failed_logins())
    generic_error = {"detail": "Invalid email or password."}
    assert wrong_password.status_code == 401
    assert inactive_login.status_code == unknown_login.status_code == 401
    assert wrong_password.json() == inactive_login.json() == unknown_login.json() == generic_error
    assert SYNTHETIC_PASSWORD not in inactive_login.text
    assert encoded_password not in inactive_login.text
    assert count_rows(context.database_session, UserSession) == 0


def test_current_user_rejects_invalid_session_states_without_creating_sessions(
    auth_api_integration_context,
    database_session: Session,
):
    context = auth_api_integration_context
    active_user = User(
        full_name="Synthetic Current User",
        email_normalized=f"current-{uuid4().hex}@example.com",
        password_hash="synthetic-hash-placeholder",
        is_active=True,
    )
    inactive_user = User(
        full_name="Synthetic Inactive User",
        email_normalized=f"inactive-current-{uuid4().hex}@example.com",
        password_hash="synthetic-hash-placeholder",
        is_active=False,
    )
    database_session.add_all([active_user, inactive_user])
    database_session.flush()

    valid_token = generate_session_token(settings=context.auth_settings)
    expired_token = generate_session_token(settings=context.auth_settings)
    revoked_token = generate_session_token(settings=context.auth_settings)
    inactive_token = generate_session_token(settings=context.auth_settings)
    unknown_token = generate_session_token(settings=context.auth_settings)
    now = datetime.now(UTC)
    valid_session = add_session(database_session, active_user, valid_token)
    add_session(
        database_session,
        active_user,
        expired_token,
        expires_at=now - timedelta(seconds=1),
    )
    add_session(
        database_session,
        active_user,
        revoked_token,
        revoked_at=now - timedelta(minutes=1),
    )
    add_session(database_session, inactive_user, inactive_token)
    sessions_before_requests = count_rows(database_session, UserSession)

    async def check_session_states():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            failures = []
            failures.append(await client.get("/api/v1/auth/me"))
            client.cookies.set(context.auth_settings.session_cookie_name, "malformed-token")
            failures.append(await client.get("/api/v1/auth/me"))
            client.cookies.set(context.auth_settings.session_cookie_name, unknown_token)
            failures.append(await client.get("/api/v1/auth/me"))
            client.cookies.set(context.auth_settings.session_cookie_name, expired_token)
            failures.append(await client.get("/api/v1/auth/me"))
            client.cookies.set(context.auth_settings.session_cookie_name, revoked_token)
            failures.append(await client.get("/api/v1/auth/me"))
            client.cookies.set(context.auth_settings.session_cookie_name, inactive_token)
            failures.append(await client.get("/api/v1/auth/me"))

            client.cookies.set(context.auth_settings.session_cookie_name, valid_token)
            valid = await client.get("/api/v1/auth/me")
            client.cookies.clear()
            query_id = await client.get(
                "/api/v1/auth/me",
                params={"user_id": str(active_user.id)},
            )
            return failures, valid, query_id

    failures, valid_response, query_id_response = asyncio.run(check_session_states())
    assert all(response.status_code == 401 for response in failures)
    assert all(response.json() == {"detail": "Authentication required."} for response in failures)
    assert valid_response.status_code == 200
    assert valid_response.json()["id"] == str(active_user.id)
    assert valid_response.json()["email"] == active_user.email_normalized
    assert "password_hash" not in valid_response.text
    assert valid_token not in valid_response.text
    assert query_id_response.status_code == 401
    assert query_id_response.json() == {"detail": "Authentication required."}
    assert count_rows(database_session, UserSession) == sessions_before_requests
    database_session.refresh(valid_session)
    assert valid_session.revoked_at is None


def test_csrf_rejections_do_not_create_users_or_sessions(
    auth_api_integration_context,
    database_session: Session,
):
    user_count_before = count_rows(database_session, User)
    session_count_before = count_rows(database_session, UserSession)
    email = f"csrf-rejected-{uuid4().hex}@example.com"

    async def rejected_requests():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            payload = {
                "full_name": "Synthetic CSRF Rejection",
                "email": email,
                "password": SYNTHETIC_PASSWORD,
            }
            no_cookie = await client.post(
                "/api/v1/auth/register",
                json=payload,
                headers={"Origin": TRUSTED_ORIGIN},
            )
            csrf = await issue_csrf_token(client)
            missing_header = await client.post(
                "/api/v1/auth/register",
                json=payload,
                headers={"Origin": TRUSTED_ORIGIN},
            )
            mismatched_header = await client.post(
                "/api/v1/auth/register",
                json=payload,
                headers=request_headers(f"{csrf}tampered"),
            )
            return no_cookie, missing_header, mismatched_header

    rejected = asyncio.run(rejected_requests())
    assert all(response.status_code == 403 for response in rejected)
    assert all(response.json() == {"detail": "CSRF validation failed."} for response in rejected)
    assert count_rows(database_session, User) == user_count_before
    assert count_rows(database_session, UserSession) == session_count_before


def test_registration_rate_limit_rejects_before_database_mutation(
    auth_api_integration_context,
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
):
    import dataclasses

    from app.security import rate_limit_dependencies

    context = auth_api_integration_context
    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: dataclasses.replace(context.rate_settings, registration_ip_max=1),
    )
    accepted_email = f"rate-accepted-{uuid4().hex}@example.com"
    rejected_email = f"rate-rejected-{uuid4().hex}@example.com"

    async def limited_registrations():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            csrf = await issue_csrf_token(client)
            accepted = await client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Synthetic Rate Limited User",
                    "email": accepted_email,
                    "password": SYNTHETIC_PASSWORD,
                },
                headers=request_headers(csrf),
            )
            next_csrf = await issue_csrf_token(client)
            rejected = await client.post(
                "/api/v1/auth/register",
                json={
                    "full_name": "Synthetic Rejected User",
                    "email": rejected_email,
                    "password": SYNTHETIC_PASSWORD,
                },
                headers=request_headers(next_csrf),
            )
            return accepted, rejected

    accepted, rejected = asyncio.run(limited_registrations())
    assert accepted.status_code == 201
    assert rejected.status_code == 429
    assert int(rejected.headers["retry-after"]) > 0
    assert rejected.headers["cache-control"] == "no-store"
    assert rejected_email not in rejected.text
    assert database_session.scalar(
        select(User).where(User.email_normalized == accepted_email)
    ) is not None
    assert database_session.scalar(
        select(User).where(User.email_normalized == rejected_email)
    ) is None
    assert count_rows(database_session, UserSession) == 0
