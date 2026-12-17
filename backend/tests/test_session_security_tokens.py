"""Unit tests for opaque session token generation and expiration."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.core.auth_config import AuthSettings
from app.security.tokens import (
    SessionTokenError,
    calculate_session_expiration,
    generate_session_token,
    hash_session_token,
    is_session_expired,
    is_valid_session_token,
    session_token_matches,
)


@pytest.fixture
def auth_settings():
    return AuthSettings(_env_file=None, app_env="development")


def test_session_tokens_are_independent_and_use_at_least_256_bits(auth_settings):
    first = generate_session_token(settings=auth_settings)
    second = generate_session_token(settings=auth_settings)

    assert first != second
    assert is_valid_session_token(first)
    assert len(first) >= 43
    assert auth_settings.session_token_bytes >= 32


def test_token_hash_is_deterministic_and_does_not_equal_raw_token():
    token = "synthetic_token_value_abcdefghijklmnopqrstuvwxyz0123456789"

    first_digest = hash_session_token(token)
    second_digest = hash_session_token(token)

    assert first_digest == second_digest
    assert len(first_digest) == 32
    assert first_digest != token.encode("ascii")
    assert session_token_matches(token, first_digest)
    assert not session_token_matches(
        "another_synthetic_token_value_abcdefghijklmnopqrstuvwxyz0123456789",
        first_digest,
    )


@pytest.mark.parametrize(
    "token",
    ["", "x" * 42, "has spaces", "contains/slash", "token=padding", None],
)
def test_invalid_tokens_are_rejected_without_echoing_values(token):
    with pytest.raises(SessionTokenError) as error:
        hash_session_token(token)

    message = str(error.value)
    assert message == "Session token is invalid."
    if token:
        assert token not in message


def test_session_expiration_uses_injected_utc_clock(auth_settings):
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    expiration = calculate_session_expiration(now=now, settings=auth_settings)

    assert expiration == now + timedelta(minutes=10080)
    assert expiration.tzinfo is UTC
    assert not is_session_expired(expiration, now=expiration - timedelta(microseconds=1))
    assert is_session_expired(expiration, now=expiration)
    assert is_session_expired(expiration, now=expiration + timedelta(seconds=1))


def test_offset_expirations_are_compared_in_utc():
    utc_expiration = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    same_in_another_zone = datetime(
        2026,
        1,
        1,
        7,
        0,
        tzinfo=timezone(timedelta(hours=-5)),
    )

    assert is_session_expired(utc_expiration, now=same_in_another_zone)


@pytest.mark.parametrize("value", [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=None)])
def test_naive_expiration_or_clock_is_rejected(value):
    with pytest.raises(ValueError):
        is_session_expired(value, now=datetime(2026, 1, 1, tzinfo=UTC))

    with pytest.raises(ValueError):
        calculate_session_expiration(
            now=value,
            settings=AuthSettings(_env_file=None, app_env="development"),
        )
