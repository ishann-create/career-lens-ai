# Cloud deployment readiness review

This review reflects the repository configuration inspected for Step 41. It is
an architecture checklist, not a deployment or a guarantee that a particular
provider supports every pinned package. No external services were contacted.

## Concrete blockers and recommended solutions

| Area | Repository finding | Blocker and recommended solution |
| --- | --- | --- |
| Python runtime | The backend requirements and source target Python 3.12. | Deploy on Python 3.12 and verify every pinned wheel on the target OS/architecture. The local Step 41 environment was missing backend packages, so CI must run the lock/install and test path before a release. |
| Embeddings and memory | `sentence-transformers`, Transformers, NumPy, and PyTorch are in backend requirements. Model loading is lazy, cached per process, and configured CPU-first/local-files-only. | Large framework/model artifacts and per-worker model memory can dominate a small host. Measure cold start, RSS, concurrency, and inference latency on the chosen machine. Start with one worker and a memory budget; do not multiply model instances across workers without measuring. Pre-stage the approved model artifact in a controlled image/volume and verify its checksum. |
| Ollama | The generation client defaults to `http://localhost:11434`, with bounded timeout, output, retry, and concurrency settings. | This assumes a private local Ollama runtime and configured model. Never expose Ollama publicly. |
| Groq | A provider-compatible Groq client now supports HTTPS JSON Schema generation with bounded output, timeout, retries, and explicit per-generation consent. | Supply the API key through a backend secret manager. Review provider terms, retention, regional processing, cost quotas, and service limits before selecting Groq in a public deployment. Minimized canonical career data can still be personal data. |
| PostgreSQL TLS | Database URL settings normalize to Psycopg 3 and preserve PostgreSQL query parameters. Production Neon URLs require `sslmode=verify-full`; `DB_SSLROOTCERT` can select a trusted CA bundle. | Verify the selected CA file and hostname against the deployed Neon endpoint. Keep credentials in the secret store and database ingress private. |
| Pool capacity | Pool settings remain configurable; the production example starts with pool size 2 and overflow 1 per process. | Budget approximately `(pool_size + max_overflow) × API process count`, plus migration and operations connections. Keep this small for Neon Free and measure before increasing. |
| Migrations | Alembic is configured to run explicitly; application startup does not apply migrations. | Keep schema changes as a release job with a migration identity, reviewed `upgrade head --sql` preview, backup/restore plan, and one controlled runner. Do not run migrations in every web worker startup. |
| CORS, CSRF, cookies | CORS and trusted origins are explicit environment lists; CSRF uses signed tokens. Auth settings require Secure cookies for `APP_ENV=production`. | Serve HTTPS and use exact production origins in both policies. Prefer frontend and API on the same registrable site (for example `app.example` and `api.example`) to avoid third-party cookie restrictions. Check browser cookie behavior for the chosen domains and SameSite policy. Never use wildcard credentialed CORS. |
| Frontend API origin | The Vercel deployment proxies same-origin `/api/*` requests to the Render backend; production defaults to `window.location.origin`. | Leave `VITE_API_BASE_URL` unset in Vercel. Keep the localhost value from `.env.example` for development only, and configure the deployed Vercel origin explicitly in backend CORS and CSRF settings. |
| SPA refresh | The app uses `BrowserRouter` paths including `/history/:analysisId` and `/interview-sessions/:sessionId`. | Configure the static host/reverse proxy to serve `index.html` for client-side routes while preserving `/api` and static asset routing. Verify direct refresh and deep links in staging. |
| Health checks | `/health` is a simple application health endpoint; a database health route exists separately. | Configure liveness to check process health and readiness to check required dependencies with a timeout. Keep health responses free of model, database, and configuration details. Do not make a slow model download part of liveness. |
| Rate limiting | Limits use bounded in-process state. | This is not a shared quota across workers or replicas. Before multi-process public exposure, add an atomic shared limiter or enforce equivalent limits at a trusted edge. Keep endpoint classes separate and honor `Retry-After`. |
| Logging/privacy | API responses and selected diagnostics are sanitized; saved snapshots allowlist data. | Centralize logs without request bodies, resume text, email, tokens, SQL parameters, or DB URLs. Define retention/access policy, request correlation IDs, alerting, and redaction tests. Confirm reverse proxy and provider logs do not capture sensitive bodies. |
| Upload resources | PDF/DOCX uploads have a 5 MiB application limit; DOCX expanded archives are separately bounded. Processing is in memory. | Enforce matching body limits at the proxy, request timeouts, worker concurrency limits, and memory monitoring. A per-file limit does not cap aggregate concurrent memory use. Reject oversized requests before expensive processing. |
| Errors | Client errors are generally sanitized, and production API docs are disabled by `APP_ENV`. | Verify the actual deployed `APP_ENV`, debug settings, proxy error pages, and logs. Keep stack traces and provider diagnostics server-side and sanitized. Add a central error-monitoring policy that does not capture sensitive payloads. |
| Secrets | Backend settings read environment-backed configuration; `.env.example` contains placeholders. | Use the host secret manager, least-privilege service identities, rotation, and separate development/test/production values. Never bake credentials or CSRF keys into container layers or frontend `VITE_*` values. |
| AI cost and latency | Ollama has bounded request settings and one retry at most; embedding work is synchronous in service flow. | Set request concurrency, per-operation rate limits, worker timeouts, and queue/overload behavior. Track model latency and memory. If using a paid hosted service later, add explicit budgets and quotas before turning it on. |

## Low-cost recommended architecture

For an initial public beta, use one modest Linux VM running a reverse proxy and
one FastAPI process/container, with a private managed PostgreSQL instance that
supports verified TLS. Serve the static React build from the proxy or a low-cost
static host on the same registrable site. Use the host's secret manager and
restrict database ingress to the application. Keep the embedding model local
and pre-staged only if measured memory allows it; otherwise deploy a separately
scaled private embedding worker after a cost and privacy review. Run Ollama as a
private co-located service only when capacity testing supports it. Do not
expose model or database ports publicly.

This single-process starting shape avoids claiming distributed rate limiting
while the limiter is process-local. If traffic requires replicas, first add a
shared atomic limiter, budget aggregate database connections, and measure model
memory per worker. Use a separate one-off migration job. Add backups and test a
restore before storing user reports in production.

## Staging sign-off checklist

- Confirm Python 3.12 dependency installation, backend suite, `pip check`, and
  `alembic check` in CI; verify the embedding artifact is present without
  runtime downloads.
- Confirm verified PostgreSQL TLS, least-privilege role, private network,
  connection budget, backup restore, and an explicit migration release step.
- Test HTTPS Secure/HttpOnly cookies, CSRF, trusted origin rejection, credential
  CORS, login/logout, session expiry, and cross-user resource isolation in a
  real staging browser.
- Refresh deep SPA routes and verify the compiled frontend points at the
  intended API URL.
- Verify upload body limits at proxy and application layers, plus concurrency
  behavior under the available memory limit.
- Verify model unavailable/timeout paths, fallback labels, `Retry-After`, and
  sanitized logs. Review human-rated Ollama output; schema validity alone does
  not prove factual quality.
- Run `npm audit` and review findings. Do not apply automatic breaking upgrades
  as part of deployment preparation.

No cloud resources have been created and no AI provider was contacted for this
review.

## Neon PostgreSQL configuration

Local development remains on the existing `DB_HOST`, `DB_PORT`, `DB_NAME`,
`DB_USER`, `DB_PASSWORD`, and `DB_SCHEMA` settings. For a managed target, the
application prefers `DATABASE_URL`; Alembic prefers `DATABASE_DIRECT_URL` and
falls back to `DATABASE_URL`. Both URL settings are optional and are stored as
secret settings. Standard `postgres://` and `postgresql://` URLs are normalized
to `postgresql+psycopg`. URL-encoded passwords and supported query parameters,
including `channel_binding=require`, are preserved.

`DB_SSLMODE` and `DB_SSLROOTCERT` are optional overrides. Production Neon
connections reject unverified modes and use `verify-full` when no mode is
specified. `verify-full` checks both the trusted CA chain (libpq's default CA
store or the configured `DB_SSLROOTCERT`) and the server hostname. The production example
uses a small per-process pool, and the engine caps production Neon pools at
size 2 with overflow 1 even if local defaults are also present. Count all API
processes when budgeting the Neon connection limit. `.env.production` is never
auto-loaded: provide its values through a secret manager or an explicit
operator action.

### Explicit connectivity check

After creating `backend/.env.production` from
`backend/.env.production.example`, replace every placeholder with Neon values
without committing the completed file. From PowerShell:

```powershell
Set-Location .\backend
python .\cloud_database_demo.py --env-file .\.env.production
```

The diagnostic requires this explicit file, refuses local DB-only fallback,
requires an endpoint under `*.neon.tech` and `sslmode=verify-full`, then runs
read-only `SELECT` checks. It reports the connection identity, TLS status,
schema privileges, application table count, and the revision if the version
table exists. It never applies migrations or displays URLs, credentials, SQL
parameters, or raw driver errors. This command was not run against Neon during
implementation.

### Explicit Alembic target selection

Review the SQL preview first. The snippet below loads only the selected file
into the child process environment (without printing values) and runs Alembic
using the direct URL. It does not apply a migration:

```powershell
@'
from dotenv import dotenv_values
import os
import subprocess
import sys

values = dotenv_values(".env.production")
if values.get("APP_ENV") != "production" or not values.get("DATABASE_DIRECT_URL"):
    raise SystemExit("Selected file must contain APP_ENV=production and DATABASE_DIRECT_URL")
environment = os.environ.copy()
database_names = {
    "APP_ENV", "DATABASE_URL", "DATABASE_DIRECT_URL", "DB_HOST", "DB_PORT",
    "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SCHEMA", "DB_SSLMODE",
    "DB_SSLROOTCERT", "DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT",
    "DB_POOL_RECYCLE", "DB_CONNECT_TIMEOUT",
}
for name in database_names:
    environment.pop(name, None)
environment.update({key: value for key, value in values.items() if value is not None})
raise SystemExit(subprocess.call(
    [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
    env=environment,
))
'@ | python -
```

Only after reviewing that preview and obtaining the normal release approval,
run the same snippet with `"--sql"` removed from the final argument list to
apply `upgrade head`. Do not place credentials directly in shell command-line
arguments. Alembic uses `DATABASE_DIRECT_URL` when both URLs are present and
retains the configured `career_lens` search path and
`career_lens.alembic_version` table.
