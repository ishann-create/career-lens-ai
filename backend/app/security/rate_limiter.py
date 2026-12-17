"""Thread-safe sliding-window rate limiting with bounded in-memory storage."""

from collections import deque
from dataclasses import dataclass, field
import hashlib
import hmac
import ipaddress
import math
import time
from threading import RLock
from typing import Callable, Protocol


@dataclass(frozen=True)
class RateLimitDecision:
    """The outcome of one atomic consume operation."""

    allowed: bool
    retry_after: int = 0


class RateLimitStore(Protocol):
    """Storage contract that can later be implemented by a shared Redis store."""

    def consume(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision: ...

    def reset(self, key: str) -> None: ...


@dataclass
class _Window:
    events: deque[float] = field(default_factory=deque)
    window_seconds: int = 0


class InMemoryRateLimiter:
    """A bounded sliding-window store safe for concurrent worker threads.

    Active identities are never evicted to make room. At capacity, new
    identities are rejected until an expired entry can be cleaned up.
    """

    def __init__(
        self,
        *,
        max_identities: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_identities < 1:
            raise ValueError("max_identities must be positive")
        self._max_identities = max_identities
        self._clock = clock
        self._windows: dict[str, _Window] = {}
        self._lock = RLock()
        self._operations = 0

    def _purge(self, key: str, window: _Window, now: float) -> None:
        cutoff = now - window.window_seconds
        while window.events and window.events[0] <= cutoff:
            window.events.popleft()
        if not window.events:
            self._windows.pop(key, None)

    def cleanup(self) -> int:
        """Remove all expired identity entries and return the number removed."""
        now = self._clock()
        with self._lock:
            before = len(self._windows)
            for key, window in list(self._windows.items()):
                self._purge(key, window, now)
            return before - len(self._windows)

    def consume(self, key: str, *, limit: int, window_seconds: int) -> RateLimitDecision:
        """Atomically accept an event or return its positive retry delay."""
        if limit < 1 or window_seconds < 1:
            raise ValueError("limit and window_seconds must be positive")
        now = self._clock()
        with self._lock:
            self._operations += 1
            if self._operations % 128 == 0:
                for stored_key, stored_window in list(self._windows.items()):
                    self._purge(stored_key, stored_window, now)
            window = self._windows.get(key)
            if window is not None:
                window.window_seconds = window_seconds
                self._purge(key, window, now)
                window = self._windows.get(key)

            if window is None:
                if len(self._windows) >= self._max_identities:
                    for stored_key, stored_window in list(self._windows.items()):
                        self._purge(stored_key, stored_window, now)
                if len(self._windows) >= self._max_identities:
                    earliest_expiry = min(
                        (events.events[0] + events.window_seconds for events in self._windows.values() if events.events),
                        default=now + 1,
                    )
                    return RateLimitDecision(False, max(1, math.ceil(earliest_expiry - now)))
                window = _Window(window_seconds=window_seconds)
                self._windows[key] = window

            if len(window.events) >= limit:
                return RateLimitDecision(
                    False,
                    max(1, math.ceil(window.events[0] + window_seconds - now)),
                )
            window.events.append(now)
            return RateLimitDecision(True)

    def reset(self, key: str) -> None:
        """Clear one identity's window, for example after successful login."""
        with self._lock:
            self._windows.pop(key, None)

    @property
    def tracked_identity_count(self) -> int:
        """Expose a safe count for tests and local diagnostics."""
        with self._lock:
            return len(self._windows)


def normalize_client_ip(host: str | None) -> str:
    """Canonicalize the socket peer address; forwarding headers are ignored."""
    if not host:
        return "unknown"
    try:
        return ipaddress.ip_address(host).compressed
    except ValueError:
        # ASGI test clients can use a non-IP peer name. The value still comes
        # from the server's connection metadata, never a request header.
        return f"peer:{host.strip().lower()}"


def make_rate_limit_key(scope: str, identity: str, key: bytes) -> str:
    """HMAC identities before storage and separate counters by policy scope."""
    digest = hmac.new(
        key,
        f"career-lens/rate-limit/v1\0{scope}\0{identity}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{scope}:{digest}"
