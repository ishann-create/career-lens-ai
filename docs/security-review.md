# Defensive security review

This is a source and test coverage review, not a penetration test or a
production certification. No external targets were tested.

## Controls found in the repository

| Area | Existing control |
| --- | --- |
| Passwords | Passwords are hashed with Argon2; authentication returns generic failures and does not return stored hashes. |
| Sessions | Random opaque session tokens are stored as hashes, checked for expiry/revocation, and resolved to active users. Logout revokes the current session and clears its cookie. |
| Cookies and CSRF | Session cookie configuration supports HttpOnly, Secure, SameSite and path settings. State-changing browser endpoints validate a signed, session-bound CSRF token and an explicit trusted Origin. |
| CORS | Credentialed CORS uses configured explicit origins; wildcard credentialed origins are rejected. |
| Authorization | Private analysis and guidance queries scope by both resource ID and authenticated owner. Missing and non-owned records use the same not-found behavior where applicable. |
| Cache | Private responses use `Cache-Control: no-store`. |
| Rate limits | Login, registration, resume analysis, recommendations, interviews and ordinary reads have distinct limits. Identity keys are pseudonymized. Current storage is process-local and bounded. |
| Uploads | Resume upload is limited to 5 MiB and PDF/DOCX extensions. PDF signature and parser checks are applied; DOCX ZIP structure and expanded size are checked. Inputs are processed in memory and document errors are sanitized. |
| Persistence | Saved analysis snapshots use an allowlist and omit raw resume text, files, raw job descriptions and embedding vectors. Analysis deletion is ownership-scoped and relies on documented dependent-record cascades. |
| Diagnostics | Client errors are sanitized; registration diagnostics are restricted to development/test use and avoid request content and credential values. |
| Frontend account changes | Authentication state clears in-memory analysis data on logout, session expiry, or a change to a different user ID. No browser localStorage session token is used. |

Relevant tests are in `tests/test_password_security.py`,
`tests/test_session_security_tokens.py`, `tests/test_auth_*.py`,
`tests/test_csrf*.py`, `tests/test_rate_limit*.py`,
`tests/test_analysis_*_api.py`, `tests/test_resume_parser.py`, and the opt-in
PostgreSQL tests under `tests/integration/`. A test's presence is not proof that
every deployment configuration is safe; execute the suite in the target
environment.

## Deployment risks and required controls

1. **HTTPS and cookie configuration:** production must set
   `AUTH_COOKIE_SECURE=true`, use HTTPS end to end, and set exact production
   frontend origins in both `CSRF_TRUSTED_ORIGINS` and `CORS_ALLOWED_ORIGINS`.
   Never copy development localhost origins into a public policy.
2. **CSRF signing key:** configure a high-entropy, unpadded Base64URL key of at
   least 32 random bytes through a secret manager. Keep it out of source,
   logs, images, and client bundles. Define rotation and invalidation behavior.
3. **Database configuration:** provide least-privilege application credentials,
   encrypted network connections where supported, restricted network access,
   backups, restore drills, and a separately guarded migration role/process.
4. **Rate limiting:** the current in-memory limiter is per process. It does not
   coordinate workers, containers, or hosts and is not a sufficient distributed
   abuse control by itself. Add a shared, atomic store or an equivalent
   edge-level control before horizontally scaled public deployment. No paid
   service is required by this design, but an operationally managed shared
   store is needed for cross-process quotas.
5. **Account lifecycle:** account registration/login exist, but email
   verification, recovery, MFA, and account deletion are not implemented in
   this scope. Define verified ownership and deletion/retention behavior before
   public launch. Analysis deletion does not itself delete the user's account.
6. **Operational controls:** add centralized sanitized logs, alerting, request
   and dependency health monitoring, incident response, security updates,
   secret rotation, backup recovery, and an explicit privacy/retention policy.
7. **AI and uploads:** model output is validated structurally and unsafe
   failures use labeled fallback behavior, but factual correctness is not
   guaranteed. Keep uploaded text untrusted, limit resource consumption, and
   manually review generated guidance before making consequential decisions.

## Verification boundary

The intended checks are ordinary backend tests, `pip check`, frontend build and
lint, dependency audit, and isolated opt-in database tests. Do not run live
integration tests unless the dedicated test database configuration is verified
and explicitly enabled. This review does not assert that those commands passed
in every developer or production environment.
