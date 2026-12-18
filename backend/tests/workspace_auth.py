"""Request helpers for legacy business tests of protected workspace APIs."""

from contextvars import ContextVar, Token
from typing import Any


_workspace_credentials: ContextVar[dict[str, Any] | None] = ContextVar(
    "workspace_test_credentials", default=None
)


def set_workspace_credentials(credentials: dict[str, Any]) -> Token:
    """Set credentials only in the current test execution context."""
    return _workspace_credentials.set(credentials)


def reset_workspace_credentials(token: Token) -> None:
    """Restore the previous credentials after a test finishes."""
    _workspace_credentials.reset(token)


def configure_workspace_client(client) -> None:
    """Add synthetic cookies and CSRF headers to one isolated test client."""
    credentials = _workspace_credentials.get()
    if credentials is None:
        raise RuntimeError("A synthetic authenticated workspace fixture is required.")
    cookie_path = credentials.get("cookie_path", "/")
    for name, value in credentials.get("cookies", {}).items():
        client.cookies.set(name, value, path=cookie_path)
    client.headers.update(credentials.get("headers", {}))
