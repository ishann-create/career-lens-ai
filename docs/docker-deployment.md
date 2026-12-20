# Docker deployment

This guide describes a single-container API deployment for a small Linux
container host. The image uses Python 3.12, installs only
`backend/requirements-cloud.txt`, and includes the pinned ONNX model artifacts
verified by `backend/prepare_onnx_model.py`. The image has no PyTorch,
Transformers, Sentence Transformers, or runtime model download path. It runs
Uvicorn as a non-root user with one worker because current rate-limit counters
are process-local.

## Required production configuration

Copy `backend/.env.production.example` to a local, ignored
`backend/.env.production` only when using Docker locally. Do not put the
completed file in the image or source control. In a hosted environment, set
these as runtime environment variables or secret-manager values:

| Setting | Purpose |
| --- | --- |
| `APP_ENV=production` | Enables fail-closed production checks. |
| `DATABASE_URL` | Neon pooled application URL with `sslmode=verify-full` and `channel_binding=require`. |
| `DATABASE_DIRECT_URL` | Direct Neon connection reserved for explicit Alembic operations. |
| `DB_SCHEMA=career_lens` | Application schema. |
| `DB_SSLMODE=verify-full` | Require certificate-chain and hostname verification. |
| `DB_SSLROOTCERT=/etc/ssl/certs/ca-certificates.crt` | Trusted Debian CA bundle in the image. |
| `AI_PROVIDER=groq` and `GROQ_API_KEY` | Select Groq. Inject the key as a runtime secret. |
| `EMBEDDING_PROVIDER=onnxruntime` | Use the baked local CPU model. The Dockerfile sets its paths, one CPU thread, and bounded inference concurrency. |
| `AUTH_COOKIE_SECURE=true` | Send the session cookie only over HTTPS. |
| `AUTH_COOKIE_SAMESITE=lax` | Keep same-site cookie behavior. |
| `CSRF_SECRET_KEY` | Strong unpadded Base64URL key with at least 32 random bytes. |
| `CSRF_TRUSTED_ORIGINS` | Explicit HTTPS browser origins. |
| `CORS_ALLOWED_ORIGINS` | Explicit HTTPS frontend origins, all also in the CSRF list. |
| `RATE_LIMIT_HASH_KEY` | Strong unpadded Base64URL key with at least 32 random bytes. |

The application rejects production startup when the required security and
provider settings are missing or unsafe. It does not call Groq during startup
or health checks. Set Neon pool values conservatively; the image defaults to
pool size 2 and overflow 1 per process. These values multiply by the number of
container replicas.

## Build and run locally

Run from the repository root in PowerShell. Docker must be installed and
running. The first build downloads the pinned model in a disposable build
stage and checks its SHA-256 before copying artifacts to the runtime stage.

```powershell
docker build --file backend/Dockerfile --tag careerlens-api:local backend
docker run --rm --name careerlens-api --publish 8000:8000 --env-file backend/.env.production careerlens-api:local
```

The backend listens on `0.0.0.0` and uses the hosting provider's `PORT`,
defaulting to 8000. Do not pass secrets through Docker build arguments or
Dockerfile `ENV` instructions. Use the platform's runtime secret facility.

## Build from GitHub in a cloud host

Connect the repository to the host's Docker build service and set the build
context to `backend/` with Dockerfile path `Dockerfile`. The backend
`.dockerignore` excludes local environments, credentials, model caches,
reports, logs, tests and private documents. Configure the environment and
secret variables in the host dashboard after the image is built. Verify that
the host deploys the intended commit and that build logs do not print secret
values. Keep the public frontend origin exact; do not enable wildcard
credentialed CORS.

## Health checks

`GET /health` is lightweight liveness and does not access PostgreSQL. Configure
the container orchestrator's liveness probe to use it.

`GET /ready` validates production configuration and performs a read-only
`SELECT 1` against PostgreSQL. It does not call Groq or load an embedding
model. It returns only `ready` or `not_ready`, and uses `Cache-Control:
no-store`. Use it for readiness, not liveness. A successful readiness check
does not prove migrations are current or that every business query succeeds.

## Separate migration procedure

Do not run migrations in API container startup. First create/review a SQL
preview against the explicitly selected production file, using the direct
Neon URL. From `backend/`:

```powershell
@'
from dotenv import dotenv_values
import os
import subprocess
import sys

values = dotenv_values(".env.production")
if values.get("APP_ENV") != "production" or not values.get("DATABASE_DIRECT_URL"):
    raise SystemExit("Selected file must contain production settings and a direct URL")
environment = os.environ.copy()
for name in ("APP_ENV", "DATABASE_URL", "DATABASE_DIRECT_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SCHEMA", "DB_SSLMODE", "DB_SSLROOTCERT"):
    environment.pop(name, None)
database_names = {"APP_ENV", "DATABASE_URL", "DATABASE_DIRECT_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "DB_SCHEMA", "DB_SSLMODE", "DB_SSLROOTCERT"}
environment.update({name: values[name] for name in database_names if values.get(name) is not None})
raise SystemExit(subprocess.call([sys.executable, "-m", "alembic", "upgrade", "head", "--sql"], env=environment))
'@ | python -
```

Review the generated SQL and target before any separately approved migration
execution. To apply, use the same explicit environment-loading procedure and
replace the final Alembic arguments with `upgrade head`; do not put credentials
in a command-line argument. This guide does not run or authorize a migration.

## Frontend and API placement

The simplest cookie-auth deployment puts frontend and API behind one HTTPS
origin, such as `https://career.example.com` with `/api` reverse-proxied to the
backend. This avoids cross-site cookie behavior while preserving credentialed
requests. A separate API origin is supported only when exact HTTPS origins,
CORS credentials, CSRF trusted origins, cookie policy and browser behavior are
configured and tested together. Do not use wildcard origins. Configure the
frontend's production API base URL through its build-time environment setting
and ensure SPA history routes fall back to the frontend entry point.

## Measure complete application memory

The ONNX embedding benchmark measured about 235 MB peak for its embedding
process, but that is not the complete API container footprint. It excludes
some combination of Python/FastAPI, database drivers, request buffers and
other runtime state. After starting a synthetic or approved staging instance,
measure the complete container:

```powershell
docker stats --no-stream careerlens-api
docker inspect --format '{{.HostConfig.Memory}}' careerlens-api
```

Then exercise representative small and maximum-allowed synthetic uploads and
matching requests while sampling `docker stats`. Configure a host memory limit
with headroom over observed peak, and verify graceful behavior at that limit.
Do not use real resumes for load checks. A model-loading first request may
increase RSS; readiness intentionally does not load it.

## Production checklist

- [ ] Use a supported Python 3.12 Linux container host and set an explicit memory limit.
- [ ] Inject database, Groq, CSRF and rate-limit secrets at runtime only.
- [ ] Use Neon TLS `verify-full`, trusted CA roots and the intended production database/schema.
- [ ] Keep `DATABASE_DIRECT_URL` for deliberate migration jobs; never auto-migrate at API startup.
- [ ] Set exact HTTPS CORS and CSRF origins and secure HttpOnly cookies.
- [ ] Keep one worker until rate limits use shared storage; account for per-replica database pools.
- [ ] Confirm the host routes `PORT` and supports SPA fallback if serving the frontend there.
- [ ] Configure liveness `/health` and readiness `/ready` separately.
- [ ] Review upload limits, request timeouts, logs and provider costs in the host configuration.
- [ ] Measure full-container memory under synthetic representative load.
- [ ] Verify backups, restore procedure, migration review and secret rotation outside this container build.
- [ ] Confirm deployment logs and diagnostics contain no credentials, tokens, resume text or raw request bodies.

This is deployment preparation, not a production-readiness certification. The
application still has process-local rate limits and requires operational
monitoring, backup, migration and incident-response procedures.
