# Cloud deployment readiness review

This review reflects the repository configuration inspected for Step 41. It is
an architecture checklist, not a deployment or a guarantee that a particular
provider supports every pinned package. No external services were contacted.

## Concrete blockers and recommended solutions

| Area | Repository finding | Blocker and recommended solution |
| --- | --- | --- |
| Python runtime | The backend requirements and source target Python 3.12. | Deploy on Python 3.12 and verify every pinned wheel on the target OS/architecture. The local Step 41 environment was missing backend packages, so CI must run the lock/install and test path before a release. |
| Embeddings and memory | `sentence-transformers`, Transformers, NumPy, and PyTorch are in backend requirements. Model loading is lazy, cached per process, and configured CPU-first/local-files-only. | Large framework/model artifacts and per-worker model memory can dominate a small host. Measure cold start, RSS, concurrency, and inference latency on the chosen machine. Start with one worker and a memory budget; do not multiply model instances across workers without measuring. Pre-stage the approved model artifact in a controlled image/volume and verify its checksum. |
| Ollama | The generation client defaults to `http://localhost:11434`, with bounded timeout, output, retry, and concurrency settings. | This assumes a private local Ollama runtime and configured model. A hosted deployment needs a private co-located runtime or an explicit provider adapter. No hosted provider adapter exists in this review; never expose Ollama publicly or silently send resumes to another provider. Keep AI optional and retain honestly labeled fallback behavior. |
| Hosted AI compatibility | Recommendation/interview services depend on Ollama structured-generation interfaces and validation. | A hosted model is not a URL-only substitution. Implement a provider interface, data-processing review, timeout/token/cost limits, structured-output validation, source labeling, and mocked tests before enabling one. Do not send customer data externally without a privacy decision. |
| PostgreSQL TLS | `create_database_url()` builds a Psycopg URL; engine options set timeouts, pool bounds, `pool_pre_ping`, and schema search path. No explicit DB SSL mode/certificate setting is present in the inspected session configuration. | For remote PostgreSQL require TLS with certificate verification through a supported Psycopg/SQLAlchemy setting and test it against the host CA. Do not accept unverified TLS as a substitute. Keep database ingress private. |
| Pool capacity | Pool settings are configurable; current example defaults are pool size 5 and overflow 5 per process. | Budget approximately `(pool_size + max_overflow) × API process count`, plus migrations and operations. Set provider connection caps accordingly, use a pooler only after transaction/session compatibility review, and load-test pool timeout behavior. |
| Migrations | Alembic is configured to run explicitly; application startup does not apply migrations. | Keep schema changes as a release job with a migration identity, reviewed `upgrade head --sql` preview, backup/restore plan, and one controlled runner. Do not run migrations in every web worker startup. |
| CORS, CSRF, cookies | CORS and trusted origins are explicit environment lists; CSRF uses signed tokens. Auth settings require Secure cookies for `APP_ENV=production`. | Serve HTTPS and use exact production origins in both policies. Prefer frontend and API on the same registrable site (for example `app.example` and `api.example`) to avoid third-party cookie restrictions. Check browser cookie behavior for the chosen domains and SameSite policy. Never use wildcard credentialed CORS. |
| Frontend API origin | `VITE_API_BASE_URL` is read during the Vite build, with a localhost development default. | Supply the public API URL at build time or adopt a deliberate same-origin `/api` proxy strategy. Validate the built asset has the intended origin; changing the server environment after build does not rewrite bundled Vite values. |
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
