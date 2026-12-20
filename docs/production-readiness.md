# Production readiness

## Current assessment

CareerLens AI has substantial application-level validation, authentication,
ownership checks, CSRF protection, upload validation, persistence boundaries,
and frontend loading/error handling. It is **not yet cleared for public
production deployment**. The checklist below separates source-level controls
from operational work that cannot be completed by a repository change alone.

## Required configuration

Set these through deployment secrets/configuration, never by editing or
committing a real local environment file:

- `APP_ENV=production`.
- `AUTH_COOKIE_SECURE=true`; use a deliberate SameSite and cookie path policy.
- A strong `CSRF_SECRET_KEY` (at least 32 random bytes encoded as canonical,
  unpadded Base64URL).
- Exact HTTPS frontend origins in `CSRF_TRUSTED_ORIGINS` and
  `CORS_ALLOWED_ORIGINS`; do not use wildcard credentialed CORS.
- Production database host, port, database, least-privilege role and password
  as secret-managed `DB_*` settings. Restrict database network ingress.
- Reviewed embedding and Ollama settings appropriate to the deployment's
  privacy, resource, timeout, and availability needs. Keep Ollama private.
- Explicit, capacity-tested per-operation rate limits and a shared limiter
  strategy if running more than one application process.

The exact setting names and validators are defined in backend settings and
`backend/.env.example`; the example is documentation, not a production secret
source. Do not print a configured environment or connection URL when diagnosing
deployment issues.

## Release gates

- Run backend unit tests and `pip check` from the locked/reproducible backend
  environment. Run `python -m alembic check` against an approved schema
  inspection target; preview SQL before any separately authorized migration.
- Run frontend `npm run build`, `npm run lint`, and `npm audit`. Review audit
  findings; do not auto-apply breaking upgrades as part of this checklist.
- Run integration tests only with the isolated PostgreSQL test database and
  `RUN_DATABASE_INTEGRATION_TESTS=1`; verify the database identity and schema
  safety guard first.
- Independently review the synthetic benchmark labels and measured report.
  Benchmark scores are not a hiring or ATS accuracy claim.
- Manually evaluate Ollama recommendations/questions and technical sample
  answers. Model JSON/schema validity does not establish factual correctness.
- Verify login, session renewal behavior, logout, CSRF rejection, origin
  rejection, ownership isolation, `no-store`, rate-limit `Retry-After`, upload
  failures, saved report deletion, and recovery paths in a staging environment.
- Verify the PDF download on supported desktop and mobile browsers with a
  generated synthetic report. A successful frontend build is not browser
  download verification.
- Review privacy notice, data retention, support process, incident response,
  backup/restore, monitoring, and account lifecycle policy.

## Recommended deployment shape

Use a modular monolith: one private FastAPI application behind a TLS-terminating
reverse proxy, one separately network-restricted PostgreSQL service, and a
private local Ollama/model runtime where inference is enabled. Serve the static
React bundle from a same-site HTTPS origin where practical. Keep application,
database, and model services on private network interfaces; expose only the
proxy. Use a managed secret store, least-privilege identities, health checks,
resource limits, structured sanitized logs, metrics, backups, and tested
restore procedures. If multiple API workers are needed, make rate-limit state
shared before relying on it to protect aggregate quotas.

Do not deploy until operational owners have addressed the risks in
`security-review.md`, selected an explicit retention and account deletion
policy, and signed off on privacy, monitoring, availability, and model output
limitations. See `cloud-deployment-readiness.md` for a provider-neutral review
of runtime, TLS, pooling, migrations, frontend routing, model hosting, and
low-cost deployment options.
