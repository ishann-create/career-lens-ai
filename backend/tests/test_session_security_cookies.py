"""Unit tests for cookie scoping and browser security attributes."""

from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie

import pytest
from fastapi import Request, Response

from app.core.auth_config import AuthSettings
from app.security.cookies import (
    clear_session_cookie,
    read_session_cookie,
    set_session_cookie,
)


def settings(**overrides):
    values = {"_env_file": None, "app_env": "development"}
    values.update(overrides)
    return AuthSettings(**values)


def request_with_cookie(value: str) -> Request:
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "headers": [(b"cookie", value.encode("ascii"))],
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 443),
        }
    )


def test_development_cookie_is_http_compatible_and_host_only():
    configured = settings(app_env="development", cookie_path="/account")
    response = Response(content="{\"status\":\"ok\"}", media_type="application/json")
    token = "synthetic_token_abcdefghijklmnopqrstuvwxyz0123456789"
    now = datetime(2026, 1, 1, tzinfo=UTC)
    expiration = now + timedelta(minutes=20, seconds=10)

    set_session_cookie(response, token, expiration, settings=configured, now=now)

    morsel = SimpleCookie(response.headers["set-cookie"])[configured.session_cookie_name]
    assert morsel.value == token
    assert morsel["httponly"]
    assert not morsel["secure"]
    assert morsel["samesite"] == "lax"
    assert morsel["path"] == "/account"
    assert not morsel["domain"]
    assert morsel["max-age"] == "1210"
    assert morsel["expires"]
    assert token.encode("ascii") not in response.body


def test_production_cookie_is_secure_and_uses_exact_server_expiration():
    configured = settings(app_env="production", cookie_secure=True, cookie_samesite="strict")
    response = Response()
    now = datetime(2026, 2, 1, tzinfo=UTC)
    expiration = now + timedelta(minutes=5)

    set_session_cookie(
        response,
        "synthetic_production_token_abcdefghijklmnopqrstuvwxyz0123456789",
        expiration,
        settings=configured,
        now=now,
    )

    morsel = SimpleCookie(response.headers["set-cookie"])[configured.session_cookie_name]
    assert morsel["secure"]
    assert morsel["httponly"]
    assert morsel["samesite"] == "strict"
    assert morsel["max-age"] == "300"
    assert "01 Feb 2026 00:05:00 GMT" in morsel["expires"]


def test_expired_session_cannot_receive_a_cookie():
    now = datetime(2026, 3, 1, tzinfo=UTC)

    with pytest.raises(ValueError):
        set_session_cookie(
            Response(),
            "synthetic_token_abcdefghijklmnopqrstuvwxyz0123456789",
            now,
            settings=settings(),
            now=now,
        )


def test_cookie_reader_uses_configured_name_and_rejects_malformed_value():
    configured = settings(session_cookie_name="custom_session")

    assert read_session_cookie(
        request_with_cookie("custom_session=synthetic_token_abcdefghijklmnopqrstuvwxyz0123456789"),
        settings=configured,
    ) == "synthetic_token_abcdefghijklmnopqrstuvwxyz0123456789"
    assert read_session_cookie(
        request_with_cookie("custom_session=bad%20token"),
        settings=configured,
    ) is None
    assert read_session_cookie(
        request_with_cookie("other_cookie=synthetic_token_abcdefghijklmnopqrstuvwxyz0123456789"),
        settings=configured,
    ) is None


def test_cookie_deletion_uses_matching_host_only_scope_and_flags():
    configured = settings(cookie_secure=True, cookie_path="/account")
    response = Response()

    clear_session_cookie(response, settings=configured)

    morsel = SimpleCookie(response.headers["set-cookie"])[configured.session_cookie_name]
    assert morsel["max-age"] == "0"
    assert morsel["path"] == "/account"
    assert not morsel["domain"]
    assert morsel["secure"]
    assert morsel["httponly"]
    assert morsel["samesite"] == "lax"
