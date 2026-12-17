"""Unit tests for the bounded sliding-window rate limiter."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core import rate_limit_config
from app.security.rate_limiter import (
    InMemoryRateLimiter,
    make_rate_limit_key,
    normalize_client_ip,
)


class FakeClock:
    def __init__(self, initial: float = 100.0):
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_sliding_window_allows_limit_then_returns_retry_after_and_expires():
    clock = FakeClock()
    limiter = InMemoryRateLimiter(clock=clock)

    assert limiter.consume("client-a", limit=2, window_seconds=10).allowed
    assert limiter.consume("client-a", limit=2, window_seconds=10).allowed
    blocked = limiter.consume("client-a", limit=2, window_seconds=10)
    assert not blocked.allowed
    assert blocked.retry_after == 10

    clock.advance(10)
    assert limiter.consume("client-a", limit=2, window_seconds=10).allowed


def test_scopes_and_clients_have_independent_counters():
    key = b"K" * 32
    limiter = InMemoryRateLimiter()
    login_ip = make_rate_limit_key("login_ip", "192.0.2.1", key)
    csrf_ip = make_rate_limit_key("csrf_ip", "192.0.2.1", key)
    other_ip = make_rate_limit_key("login_ip", "192.0.2.2", key)

    assert limiter.consume(login_ip, limit=1, window_seconds=60).allowed
    assert not limiter.consume(login_ip, limit=1, window_seconds=60).allowed
    assert limiter.consume(csrf_ip, limit=1, window_seconds=60).allowed
    assert limiter.consume(other_ip, limit=1, window_seconds=60).allowed


def test_account_identity_is_hmac_pseudonymized():
    email = "private.synthetic@example.com"
    key = make_rate_limit_key("login_account", email, b"Q" * 32)

    assert email not in key
    assert key.startswith("login_account:")


def test_concurrent_consumes_never_exceed_limit():
    limiter = InMemoryRateLimiter()

    def attempt(_index: int) -> bool:
        return limiter.consume("one-client", limit=7, window_seconds=60).allowed

    with ThreadPoolExecutor(max_workers=24) as executor:
        outcomes = list(executor.map(attempt, range(64)))

    assert sum(outcomes) == 7


def test_capacity_fails_closed_without_evicting_active_identities():
    clock = FakeClock()
    limiter = InMemoryRateLimiter(max_identities=2, clock=clock)

    assert limiter.consume("first", limit=1, window_seconds=10).allowed
    assert limiter.consume("second", limit=1, window_seconds=10).allowed
    blocked_new_identity = limiter.consume("third", limit=1, window_seconds=10)
    assert not blocked_new_identity.allowed
    assert limiter.tracked_identity_count == 2
    assert not limiter.consume("first", limit=1, window_seconds=10).allowed

    clock.advance(10)
    assert limiter.cleanup() == 2
    assert limiter.consume("third", limit=1, window_seconds=10).allowed


def test_inactive_entries_are_swept_during_normal_traffic():
    clock = FakeClock()
    limiter = InMemoryRateLimiter(max_identities=300, clock=clock)
    assert limiter.consume("expired", limit=1, window_seconds=10).allowed
    clock.advance(10)

    for index in range(127):
        assert limiter.consume(f"active-{index}", limit=1, window_seconds=60).allowed

    assert limiter.tracked_identity_count == 127


def test_ipv4_ipv6_normalization_and_forwarding_is_not_part_of_api():
    assert normalize_client_ip("192.0.2.10") == "192.0.2.10"
    assert normalize_client_ip("2001:0db8::1") == "2001:db8::1"
    assert normalize_client_ip("TESTCLIENT") == "peer:testclient"


def test_invalid_rate_limit_configuration_is_rejected_without_echoing_values(monkeypatch):
    private_value = "synthetic-private-rate-key"
    monkeypatch.setenv("RATE_LIMIT_HASH_KEY", private_value)
    rate_limit_config.get_rate_limit_settings.cache_clear()
    try:
        with pytest.raises(rate_limit_config.RateLimitConfigurationError) as error:
            rate_limit_config.get_rate_limit_settings()
        assert private_value not in str(error.value)
    finally:
        rate_limit_config.get_rate_limit_settings.cache_clear()


def test_zero_limit_configuration_is_rejected_with_field_name_only(monkeypatch):
    import base64

    key = base64.urlsafe_b64encode(b"S" * 32).rstrip(b"=").decode("ascii")
    monkeypatch.setenv("RATE_LIMIT_HASH_KEY", key)
    monkeypatch.setenv("RATE_LIMIT_LOGIN_IP_MAX", "0")
    rate_limit_config.get_rate_limit_settings.cache_clear()
    try:
        with pytest.raises(rate_limit_config.RateLimitConfigurationError) as error:
            rate_limit_config.get_rate_limit_settings()
        assert "login" in str(error.value).lower()
        assert "0" not in str(error.value)
    finally:
        rate_limit_config.get_rate_limit_settings.cache_clear()
