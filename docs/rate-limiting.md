# API rate limiting

CareerLens AI uses a small, process-local sliding-window limiter to protect
authentication and endpoints that parse or analyze uploaded resumes. The
storage contract is replaceable so a shared backend such as Redis can be added
later without changing route policy decisions. This local implementation is
not distributed or production-ready protection.

## Policies

| Endpoint | Limit | What it protects |
| --- | ---: | --- |
| `POST /api/v1/auth/login` | 10 per IP / 60 seconds | Total login work from one connecting IP |
| `POST /api/v1/auth/login` | 5 per normalized account / 300 seconds | Password attempts for known and unknown accounts |
| `POST /api/v1/auth/register` | 3 per IP / 600 seconds | Account creation work |
| `GET /api/v1/auth/csrf` | 60 per IP / 60 seconds | CSRF token generation |
| `POST /api/v1/resumes/extract` | 10 per IP / 60 seconds | Resume parsing and skill extraction |
| `POST /api/v1/matches/analyze` | 10 per IP / 60 seconds | Resume matching and embedding work |
| `POST /api/v1/recommendations/analyze` | 10 resume analyses and 5 recommendation generations per IP / 60 seconds | Shared resume analysis plus local AI recommendation work |
| `POST /api/v1/interviews/generate` | 10 resume analyses and 5 interview generations per IP / 60 seconds | Shared resume analysis plus question generation |
| Authenticated history and saved-guidance GET routes | 60 per IP and account / 60 seconds | Ordinary read traffic, independent from resume and AI-generation budgets |

Authenticated workspace analysis routes also apply an account-scoped bucket
with the corresponding configured policy limit and window. The account
identity is the authenticated user's UUID passed through the same HMAC keying
function; raw user IDs are not stored in limiter keys. IP budgets remain in
place, so rotating IP addresses does not bypass the account budget. Read-only
history and saved-guidance requests use their own read budget, so routine page
loads do not consume resume-analysis or AI-generation quotas.

All limits use the actual ASGI socket peer address. `X-Forwarded-For` and
`X-Real-IP` are ignored. IP addresses are normalized, and stored identity keys
are HMAC pseudonyms. Login account keys use the normalized email address as
input to a separate HMAC domain; neither raw email nor passwords, cookies,
session tokens, CSRF tokens, or resume content are stored by the limiter.

Login attempts reserve an account slot before password verification. Failed
attempts remain in the account window; a successful login clears that
account's attempt history, while the IP budget remains unchanged. Unknown and
existing accounts use the same process and generic credential error. This
bounded temporary account limit can still be
abused to delay a victim's login; it is not a permanent lockout. The IP limit
and expiry bound the effect, and production deployments should consider
additional risk controls that avoid account enumeration.

## Responses

An exceeded limit returns HTTP 429 with the generic body:

```json
{"detail":"Too many requests. Please try again later."}
```

Responses include a positive integer `Retry-After` in seconds and
`Cache-Control: no-store`. CORS exposes `Retry-After` only to configured
origins. The React API services display a friendly wait message and hold an
identical request locally until the advertised cooldown ends. They do not
automatically retry requests; users may retry after the cooldown.
OPTIONS preflight and health routes are not rate-limited.

## Configuration

These settings are in `backend/.env.example`; duration values are seconds.
Counts must be positive, windows must be between 1 and 86,400 seconds, and the
identity capacity must be between 100 and 1,000,000.

| Variable | Default |
| --- | ---: |
| `RATE_LIMIT_MAX_IDENTITIES` | `10000` |
| `RATE_LIMIT_LOGIN_IP_MAX` / `RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS` | `10` / `60` |
| `RATE_LIMIT_LOGIN_ACCOUNT_MAX` / `RATE_LIMIT_LOGIN_ACCOUNT_WINDOW_SECONDS` | `5` / `300` |
| `RATE_LIMIT_REGISTRATION_IP_MAX` / `RATE_LIMIT_REGISTRATION_IP_WINDOW_SECONDS` | `3` / `600` |
| `RATE_LIMIT_CSRF_IP_MAX` / `RATE_LIMIT_CSRF_IP_WINDOW_SECONDS` | `60` / `60` |
| `RATE_LIMIT_RESUME_IP_MAX` / `RATE_LIMIT_RESUME_IP_WINDOW_SECONDS` | `10` / `60` |
| `RATE_LIMIT_RECOMMENDATION_IP_MAX` / `RATE_LIMIT_RECOMMENDATION_IP_WINDOW_SECONDS` | `5` / `60` |
| `RATE_LIMIT_INTERVIEW_IP_MAX` / `RATE_LIMIT_INTERVIEW_IP_WINDOW_SECONDS` | `5` / `60` |
| `RATE_LIMIT_READ_IP_MAX` / `RATE_LIMIT_READ_IP_WINDOW_SECONDS` | `60` / `60` |

`RATE_LIMIT_HASH_KEY` is optional. If supplied, it must be unpadded Base64URL
encoding of at least 32 random bytes. Generate one in PowerShell with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

When omitted, the process generates a separate random in-memory key. That is
appropriate for local use because the buckets also live only in process
memory. An explicit key can improve pseudonym stability during one process
lifetime but does not make the limiter shared between workers.

## Storage, cleanup, and proxy deployment

Each identity has a deque of monotonic event timestamps. A lock protects
check-and-consume and reset operations across FastAPI worker threads. Expired
events are removed when checked, and inactive entries are swept periodically
and whenever the store reaches capacity. The store has a configurable maximum
number of tracked identities. At capacity, it rejects new identities with a
retry delay; it never evicts active buckets to let a caller bypass a limit.

State resets when the process restarts and is not shared between multiple
workers. Therefore a client can receive a fresh quota by reaching another
worker or restarting the service. Before deploying behind a reverse proxy,
configure the proxy's network boundary and a trusted-proxy policy, then add a
shared store such as Redis with atomic sliding-window operations and suitable
expiry. Do not start trusting forwarding headers without validating the
immediate peer against an explicit proxy allowlist.

## Local testing

Run from `backend`:

```powershell
python -m pytest tests/test_rate_limiter.py tests/test_rate_limit_api.py -q
python -m pytest tests/test_auth_login.py tests/test_auth_registration.py -q
```

The automated tests use a fake clock for window expiration and isolated
in-memory stores. No PostgreSQL, Ollama, Redis, or sleep-based wait is needed.
To manually verify, start the API, call `GET /api/v1/auth/csrf` 61 times from
one client, then inspect the 429 response's generic body, `Retry-After`,
`Cache-Control`, and CORS-exposed header. Use only synthetic accounts and
documents. Do not use forwarded headers to simulate trusted client identity.

## Future Redis replacement

Routes depend on a `RateLimitStore` interface rather than the storage details.
A Redis implementation should use an atomic server-side operation, preserve
the exact window and retry semantics, namespace keys by policy, expire inactive
keys, and retain the fail-closed capacity behavior. It also needs explicit
network access controls, authentication, secret management, monitoring, and
tests against concurrent requests before production use.
