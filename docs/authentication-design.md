# CareerLens AI authentication security foundation

This document describes the reusable authentication security pieces,
registration, login, current-user lookup, logout, and authenticated workspace
API access. The existing `users` and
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

## User registration

`POST /api/v1/auth/register` accepts a JSON object containing `full_name`,
`email`, and `password`. The response contains only `id`, `full_name`,
normalized `email`, and `created_at`. Registration does not sign the user in,
create a `user_sessions` row, or set a cookie.

Names are trimmed, must contain non-whitespace text, and are limited to the
database's 150-character column. Email is validated with the installed
`email-validator` library without a DNS lookup, trimmed, normalized, and
lowercased before storage. This matches the `uq_users_email_normalized`
database uniqueness constraint and its lowercase check. Passwords use
`SecretStr` at the request boundary and the configured length policy before
Argon2id hashing; the ORM receives only the resulting hash.

The registration service commits only after the user row has been flushed and
its generated UUID and creation timestamp are available. Any failure rolls
back the session. PostgreSQL's named email unique constraint remains the final
duplicate guard for concurrent requests; only that exact unique violation is
reported as HTTP 409. Invalid input returns 422, database connection failures
return 503, and other failures return a generic 500. Validation responses for
this route omit submitted values, so a password is not echoed in error JSON.

Returning an explicit duplicate-email response (409) can reveal whether an
address already has an account. This is useful during development, but a public
deployment should weigh account enumeration against the user experience and
may choose a generic response or email-confirmation flow.

## User login

`POST /api/v1/auth/login` accepts `email` and `password`. Email is trimmed,
validated, normalized and lowercased using the same function as registration.
The password is preserved exactly, including leading and trailing spaces.
Unknown addresses, incorrect passwords, and inactive accounts receive the
same generic HTTP 401 response. Unknown and inactive accounts also perform a
dummy Argon2 verification to reduce obvious timing differences.

Successful login generates a new opaque random session token. The database
stores only its 32-byte SHA-256 digest in `user_sessions.token_hash`, with an
aware UTC expiry and a null `revoked_at`. The session is committed before the
response sets the raw token in the configured host-only HttpOnly cookie. The
JSON body matches the public registration fields (`id`, `full_name`, `email`,
`created_at`) and never contains the password or session token. Login and
registration responses use `Cache-Control: no-store`. Database failures are
rolled back and returned with sanitized 503 or 500 messages; a failed commit
does not issue a cookie.

For local testing, start the API from `backend` with
`python -m uvicorn app.main:app --reload`, then open
`http://127.0.0.1:8000/docs`. Use a synthetic account created through the
registration endpoint, then call `/api/v1/auth/login` with its email and
password. Local HTTP settings intentionally omit the cookie's `Secure` flag;
production settings require it and must run behind HTTPS. The cookie is not
shown in the JSON response.

## Current authenticated user

`GET /api/v1/auth/me` uses the reusable `get_current_user` dependency from
`app/security/dependencies.py`. The dependency reads only the configured
HttpOnly cookie, validates its opaque token, hashes it, and looks up the
matching `user_sessions` row with its associated user. It returns the user
only when the digest matches, the session is not revoked or expired, and the
account is active. Expiration is checked against aware UTC time, including the
exact boundary (`now >= expires_at`). The lookup is read-only: it does not
create a session, renew expiry, or set another cookie. Future user-owned API
routes can use `Depends(get_current_user)` to apply the same check.

The response contains only `id`, `full_name`, normalized `email`, and
`created_at`, matching registration and login. Missing, empty, malformed,
unknown, expired, revoked, or otherwise invalid sessions receive the same
generic HTTP 401 response. Database unavailability returns a sanitized HTTP
503. Successful and failed authentication responses use
`Cache-Control: no-store`; a user ID or query-string token is not accepted as
authentication input.

To try it in Swagger UI, start the API from `backend` with
`python -m uvicorn app.main:app --reload` and visit
`http://127.0.0.1:8000/docs`. First create or use a synthetic account and call
`POST /api/v1/auth/login`; the browser receives the HttpOnly cookie. Then call
`GET /api/v1/auth/me` in the same Swagger page. Swagger cannot display the
HttpOnly token value, which is intentional. Calling `/auth/me` without a valid
cookie should return the generic 401 response.

## Logout

`POST /api/v1/auth/logout` reads only the configured cookie. For a valid token,
it computes the SHA-256 digest and performs one conditional update for that
digest where `revoked_at IS NULL` and `expires_at` is still in the future. The
database update and its conditions make concurrent and repeated requests safe:
only the current session can be revoked, and an existing `revoked_at` timestamp
is never overwritten. Session rows are retained. Missing, empty, malformed,
unknown, expired, and already revoked sessions are treated idempotently.

Logout returns HTTP 204 with an empty body and deletes the configured cookie
using the existing cookie helper. The deletion uses the same name, path,
host-only scope, `HttpOnly`, `Secure`, and `SameSite` settings, with `Max-Age=0`
and an expiration value. An absent or malformed cookie is cleared without
opening a database session. If a database transaction fails, the endpoint
returns a sanitized 503 and does not send a success response or delete the
cookie, so the browser can retry logout. Responses include a
`Cache-Control: no-store` header.

In Swagger UI, sign in through `POST /api/v1/auth/login`, call
`GET /api/v1/auth/me` to confirm the browser's HttpOnly cookie is active, then
call `POST /api/v1/auth/logout`. It should return 204; a subsequent `/auth/me`
call should return 401. Calling logout again is safe and returns 204. The
HttpOnly token is not visible in Swagger's response body.

## Protected workspace operations

Resume extraction, matching, job analysis, embeddings, recommendations, and
interview generation now use the shared active-user dependency. State-changing
workspace endpoints also require the existing signed session-bound CSRF
cookie/header pair. Authentication is checked before CSRF so missing or
invalid sessions receive generic 401; invalid CSRF receives 403. The frontend
fetches a fresh session-bound CSRF token after restoring a session and clears
user-specific in-memory data when a workspace API returns 401. See
[api-access-control.md](api-access-control.md) for the full route matrix and
testing instructions.

## Database-backed session design

The login flow generates a new opaque token for each sign-in with
`secrets.token_urlsafe(32)` or the configured byte count. The raw token is
returned only to the cookie helper for browser delivery. Store only the
32-byte SHA-256 digest in `user_sessions.token_hash`; on a later request,
hash the presented cookie token and compare the digest with
`hmac.compare_digest`. SHA-256 is appropriate here because the token already
has high random entropy; it is not appropriate for user passwords.

The configured default lifetime is seven days. Expiration timestamps are
timezone-aware UTC. A session is expired at the exact boundary (`now >=
expires_at`) and naive datetimes are rejected. Future session checks should
also reject revoked sessions and inactive users. `GET /api/v1/auth/me` now
enforces these checks for the current user.

## Browser cookies

`app/security/cookies.py` sets a host-only cookie with `HttpOnly`, configured
`Secure`, `SameSite`, and `Path` attributes. There is no `Domain` attribute,
which prevents sending the cookie to sibling subdomains. The cookie's `Max-Age`
and `Expires` cannot extend beyond the supplied server-side expiration. The
clear helper uses the same cookie name, path, and host-only scope so browsers
remove the correct cookie. The raw token is not put in a JSON response body or
browser local/session storage.

`SameSite` is defense in depth alongside the CSRF checks below. CSRF controls
do not protect against cross-site scripting; prevent and remediate XSS as a
separate security concern.

## CSRF protection

`GET /api/v1/auth/csrf` returns a signed token in JSON and sets the matching
host-only HttpOnly cookie. The token contains a version, issued-at time,
expiration time, random nonce, and HMAC-SHA256 signature over an unambiguous
dot-separated ASCII message. The signature key is derived from the configured
secret and, for signed-in requests, the current session token digest. The
session digest is never included in the CSRF token. Therefore an anonymous
token cannot authorize a request with an active login cookie, and a token
issued for one session cannot authorize a different session.

The browser must send both the cookie and the matching configured header
(`X-CSRF-Token` by default). The server compares them in constant time, checks
the signature and lifetime, then checks the request origin against an exact
trusted-origin list. `Origin: null`, untrusted origins, missing origin and
missing Referer are rejected. If Origin is absent, a trusted Referer origin is
accepted. Safe GET/HEAD requests need no CSRF token; CORS middleware handles
OPTIONS preflight requests.

Registration, login, and logout require CSRF validation before their business
operations. A successful login sets a new session cookie, which changes the
expected signature binding; clients must call `/api/v1/auth/csrf` again to get
a session-bound token. Successful logout clears both auth and CSRF cookies.
The prior authenticated token will not validate anonymously or for a later
session. To repeat logout after the first logout, fetch a fresh anonymous token
from `/api/v1/auth/csrf` and submit it with the newly set CSRF cookie. If logout
cannot reach the database, it returns 503 and retains both cookies so the
client can retry; it never claims server-side revocation succeeded.

### CSRF configuration

`backend/.env.example` lists the CSRF and CORS variables. Replace the CSRF
secret placeholder with an unpadded Base64URL string encoding at least 32
cryptographically random bytes. The application has no fallback signing key.
Generate one in PowerShell with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

| Variable | Default | Purpose |
| --- | --- | --- |
| `CSRF_SECRET_KEY` | Required | Unpadded Base64URL encoding of at least 32 random bytes |
| `CSRF_COOKIE_NAME` | `career_lens_csrf` | Host-only HttpOnly CSRF cookie name |
| `CSRF_HEADER_NAME` | `X-CSRF-Token` | Request header name; align with `VITE_CSRF_HEADER_NAME` if changed |
| `CSRF_TOKEN_TTL_SECONDS` | `3600` | Signed token lifetime, from 60 to 86,400 seconds |
| `CSRF_TRUSTED_ORIGINS` | Local frontend and backend origins | Comma-separated exact HTTP(S) origins; wildcards are rejected |
| `CORS_ALLOWED_ORIGINS` | Local Vite origins | Comma-separated frontend origins allowed to make credentialed requests |

Local defaults include `localhost` and `127.0.0.1` on ports 5173 and 8000.
Use the same hostname for the frontend API URL and browser page during local
development; `localhost` and `127.0.0.1` do not share cookies. In production,
configure exact HTTPS origins in both CSRF and CORS settings. Credentialed CORS
never uses wildcard origins. Never place `CSRF_SECRET_KEY` in a Vite variable.

### Swagger and React clients

For Swagger testing, start FastAPI from `backend` using
`python -m uvicorn app.main:app --reload` and visit
`http://127.0.0.1:8000/docs`. First call `GET /api/v1/auth/csrf`; Swagger's
browser stores the HttpOnly cookie while the response displays the CSRF token.
Copy the `csrf_token` value into the `X-CSRF-Token` header field shown for
`POST /api/v1/auth/register`, `/login`, and `/logout`. The browser supplies the
cookie automatically. A request from the docs page is trusted by the default
backend origins. After login, fetch a new token before the next state-changing
request; after logout, fetch a new anonymous token before repeating logout.

The shared React Axios client sends credentials and has a `setCsrfToken`
helper that keeps the token in module memory and adds it to state-changing
requests. A future auth flow should fetch `/api/v1/auth/csrf`, call
`setCsrfToken(response.data.csrf_token)`, and clear the in-memory value on
logout. CSRF tokens and authentication tokens must not be stored in
`localStorage` or `sessionStorage`.

## Remaining security work

Before this feature is exposed publicly or protected features are enabled,
implement and review:

- Email ownership verification before enabling account-sensitive workflows.
- Session revocation on password reset and account deactivation.
- Ownership checks on every user-specific database operation that is added.
- Shared multi-worker rate-limit storage and monitoring
  that never records credentials, hashes, or tokens.
- Production HTTPS, secure cookie deployment settings, and secret management.

Registration, login, current-user lookup, logout, and CSRF protection for
these browser authentication endpoints are implemented. Protected APIs and
local rate limits are described in [rate-limiting.md](rate-limiting.md).
Email ownership verification, deployment-specific HTTPS/origin configuration,
shared multi-worker rate limiting, and a reviewed defense-in-depth CSRF policy
are still required. The application is not production-ready.
No database schema or migration was changed.
