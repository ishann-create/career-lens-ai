# CareerLens AI authentication security foundation

This document describes the reusable security pieces added for future login
features. They do **not** add registration, login, logout, authentication
middleware, or protected API endpoints. The existing `users` and
`user_sessions` tables are not changed by this work.

## Configuration

`backend/app/core/auth_config.py` requires `APP_ENV` and loads it with the
`AUTH_*` variables from the process environment or `backend/.env`. Environment variables take
precedence over values in the file. Settings are loaded when a helper needs
them, not when the application imports the module. Tests can pass synthetic
settings directly or use `_env_file=None` to avoid reading local files.

| Setting | Default | Purpose and limit |
| --- | --- | --- |
| `APP_ENV` | Required | Existing application environment; production is detected explicitly |
| `AUTH_SESSION_COOKIE_NAME` | `career_lens_session` | Cookie name; must be a valid HTTP token |
| `AUTH_SESSION_EXPIRE_MINUTES` | `10080` | Session duration; 1 minute through 1 year |
| `AUTH_SESSION_TOKEN_BYTES` | `32` | Random bytes per token; minimum 32 |
| `AUTH_COOKIE_SECURE` | `false` | Allows HTTP on local development only |
| `AUTH_COOKIE_SAMESITE` | `lax` | `lax`, `strict`, or `none` |
| `AUTH_COOKIE_PATH` | `/` | Safe absolute cookie path |
| `AUTH_PASSWORD_MIN_LENGTH` | `15` | Minimum new password length; cannot be configured below 15 |
| `AUTH_PASSWORD_MAX_LENGTH` | `128` | Maximum new password length; cannot exceed 128 |

The defaults work for local HTTP development. Set `APP_ENV=production` and
`AUTH_COOKIE_SECURE=true` behind HTTPS in production. Production with an
insecure cookie is rejected. `SameSite=None` also requires `Secure`. The
HttpOnly setting is always enabled by code and cannot be disabled by config.
The settings use explicit environment aliases so `TEST_DB_*` and `DB_*`
settings cannot be mistaken for authentication settings.

## Passwords

`app/security/passwords.py` uses Argon2id, a deliberately slow, memory-hard
password hashing algorithm. The configured profile uses 64 MiB of memory, 3
passes, 4 lanes, a 16-byte random salt, and a 32-byte hash. Argon2 generates a
new salt for every hash, so identical passwords get different stored values.
The stored PHC-format hash includes the algorithm and parameters; plaintext
passwords and salts are never stored by these helpers.

New passwords are measured by Unicode character count. The default policy is
15–128 characters. Spaces, Unicode, and punctuation are preserved exactly;
there are no arbitrary composition rules and no trimming or truncation.
Verification does not apply the current creation policy, so a valid older
password remains verifiable after policy changes. A successful login can use
`password_hash_needs_rehash()` to identify an old Argon2 profile and replace it
after verification.

Argon2 is intentionally CPU and memory intensive. In an `async def` FastAPI
endpoint, call `hash_password` and `verify_password` through
`starlette.concurrency.run_in_threadpool` (or an equivalent worker thread)
rather than blocking the event loop. This keeps unrelated requests responsive.

Incorrect passwords and malformed hashes return a normal verification failure.
Operational Argon2 failures raise a safe `PasswordSecurityError` that does not
include the password or stored hash.

## Database-backed session design

The future session flow should generate a new opaque token for each login with
`secrets.token_urlsafe(32)` or the configured byte count. The raw token is
returned only to the cookie helper for browser delivery. Store only the
32-byte SHA-256 digest in `user_sessions.token_hash`; on a later request,
hash the presented cookie token and compare the digest with
`hmac.compare_digest`. SHA-256 is appropriate here because the token already
has high random entropy; it is not appropriate for user passwords.

The configured default lifetime is seven days. Expiration timestamps are
timezone-aware UTC. A session is expired at the exact boundary (`now >=
expires_at`) and naive datetimes are rejected. Future session checks should
also reject revoked sessions and inactive users.

## Browser cookies

`app/security/cookies.py` sets a host-only cookie with `HttpOnly`, configured
`Secure`, `SameSite`, and `Path` attributes. There is no `Domain` attribute,
which prevents sending the cookie to sibling subdomains. The cookie's `Max-Age`
and `Expires` cannot extend beyond the supplied server-side expiration. The
clear helper uses the same cookie name, path, and host-only scope so browsers
remove the correct cookie. The raw token is not put in a JSON response body or
browser local/session storage.

Cookie authentication still needs CSRF protection before deployment. `SameSite`
is useful defense in depth, but should not be the only CSRF control for future
state-changing endpoints. Use a CSRF token/origin-check strategy appropriate to
the frontend deployment.

## Remaining security work

Before authentication is exposed, implement and review:

- Registration with normalized, verified email addresses and Argon2 hashing.
- Login that verifies hashes, rotates a session token, and stores only its digest.
- Logout and session revocation, including revocation on password reset and
  account deactivation.
- Authentication middleware/dependencies and ownership checks on every
  user-specific database operation.
- CSRF defenses for cookie-authenticated state changes.
- Login and registration rate limiting, generic login errors, and monitoring
  that never records credentials, hashes, or tokens.
- Production HTTPS, secure cookie deployment settings, and secret management.

No registration/login/logout routes or middleware are implemented in this
step. No database schema or migration was changed.
