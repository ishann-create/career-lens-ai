# API access control

CareerLens AI checks authentication at the backend for workspace APIs. The
React route guard improves navigation, but a direct HTTP request must still
present a valid session cookie.

## Route access matrix

| Method and path | Access | CSRF | Notes |
| --- | --- | --- | --- |
| `GET /` | Public | No | Basic welcome response |
| `GET /health` | Public | No | Basic liveness response only |
| `GET /api/v1/auth/csrf` | Public | No | Issues anonymous or session-bound CSRF token |
| `POST /api/v1/auth/register` | Public | Yes | IP rate limited; creates an account, not a session |
| `POST /api/v1/auth/login` | Public | Yes | IP and account rate limited; sets the session cookie |
| `GET /api/v1/auth/me` | Authenticated | No | Returns public profile fields |
| `POST /api/v1/auth/logout` | Public/idempotent | Yes | Revokes only the cookie's session when present |
| `POST /api/v1/resumes/extract` | Authenticated | Yes | Resume parsing and skill extraction |
| `POST /api/v1/matches/analyze` | Authenticated | Yes | Resume matching and embeddings |
| `POST /api/v1/jobs/analyze` | Authenticated | Yes | Job-description analysis |
| `POST /api/v1/embeddings/analyze` | Authenticated | Yes | Resume embedding analysis |
| `POST /api/v1/recommendations/analyze` | Authenticated | Yes | Matching plus local AI recommendations |
| `GET /api/v1/recommendations/health` | Authenticated | No | Model availability; hidden from anonymous callers |
| `POST /api/v1/interviews/generate` | Authenticated | Yes | Interview question generation |
| `GET /api/v1/database/health` | Authenticated | No | Database status only; not a public liveness endpoint |
| `GET /docs`, `/redoc`, `/openapi.json`, `/docs/oauth2-redirect` | Public in development; disabled in production | No | Local API documentation |
| CORS `OPTIONS` preflight | Public | No | Handled by CORS middleware; does not run endpoint logic |

`/docs`, `/redoc`, and `/openapi.json` are available in local development.
When `APP_ENV=production`, those routes are disabled. Production operators
should use a private network or an operator-authenticated documentation tool.

## Session and CSRF checks

Workspace requests use the shared `get_current_user` dependency. It reads the
configured HttpOnly cookie, hashes the opaque token, and loads the session and
active user from PostgreSQL. Missing, malformed, unknown, expired, revoked, or
inactive sessions receive the same `401 Authentication required.` response.
Missing or invalid CSRF authorization on an otherwise authenticated
state-changing request receives `403 CSRF validation failed.` Database
unavailability remains a sanitized 503; rate limits remain 429 with
`Retry-After`.

For workspace writes, authentication is checked before CSRF, so an anonymous
caller receives 401. CSRF then requires a trusted Origin (or trusted Referer),
a matching configured cookie and header, an unexpired signature, and a
signature bound to the active session. GET requests do not require CSRF.
OPTIONS requests are answered by CORS middleware.

The frontend uses Axios with `withCredentials`, keeps the CSRF value in memory,
and attaches the configured header to POST/PUT/PATCH/DELETE requests. Its
FormData calls leave the multipart boundary to the browser. A protected API
401 clears the current user, CSRF token, and in-memory analysis/interview
state, then redirects to sign-in. Requests are not automatically replayed.
The API services distinguish 401, 403, 429, and 503 responses.

FastAPI may parse multipart framing before resolving route dependencies. The
protected route dependencies run before resume parsing, matching, embedding
generation, or Ollama work. Production reverse proxies should also enforce
request-body size and timeout limits.

## Rate limits

Private analysis routes retain their configured IP-based policies and apply an
additional account-scoped budget using the same limit and window. The account
key is an HMAC pseudonym of the authenticated user's UUID. Registration and
login keep their existing IP/account controls. The current limiter is
in-memory and process-local; it does not coordinate across workers or survive
restarts. See [rate-limiting.md](rate-limiting.md) before deployment.

## Frontend flow

On workspace entry, the frontend calls `GET /api/v1/auth/me`. A successful
response refreshes the session-bound CSRF token before analysis requests are
sent. An unauthorized response redirects to `/login`. If the service is
temporarily unavailable, the workspace displays a retry state rather than
assuming the visitor is signed out. When identity changes or authentication
is lost, user-specific in-memory data is cleared and stale asynchronous
responses are ignored.

## Local Swagger verification

From `backend`, start the development server:

```powershell
python -m uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs`, register and log in with a synthetic
account, then call `GET /api/v1/auth/csrf`. Copy its `csrf_token` to the
configured CSRF header parameter for a workspace POST. Swagger sends the
HttpOnly session cookie automatically in the same browser and host. A valid
call should proceed; without a session it should return 401, and with a bad
CSRF token it should return 403. CORS preflight can be checked with an
`OPTIONS` request from the frontend origin. Use only synthetic documents.

## Future ownership rules

Authentication identifies the user but does not yet save analyses, resumes,
recommendations, or interview sessions. When persistence is added, pass the
`User` returned by `get_current_user` into the service/repository. Every
private read, update, and delete must include the authenticated `user.id` in
its database predicate. Never accept a client-supplied user ID as authority.
For related records, use ownership-aware joins or composite foreign keys so a
record cannot be attached to another user's parent. Return a consistent not
found response for absent and not-owned record IDs. Add cross-user PostgreSQL
integration tests before enabling saved history.

## Deployment limitations

- Session cookies require HTTPS and `AUTH_COOKIE_SECURE=true` in production.
- Configure explicit trusted origins and credentialed CORS origins.
- Add shared rate-limit storage and a trusted-proxy policy before scaling.
- Protect operational diagnostics and logs.
- The current workspace APIs are authenticated but do not persist or scope
  analysis records because persistence is not implemented in this step.
