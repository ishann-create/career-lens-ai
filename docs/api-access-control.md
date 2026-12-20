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
| `GET /api/v1/analyses` | Authenticated | No | Lists compact saved-analysis summaries for the session user; IP and account rate limited |
| `GET /api/v1/analyses/{analysis_id}` | Authenticated | No | Returns one validated saved report owned by the session user |
| `DELETE /api/v1/analyses/{analysis_id}` | Authenticated | Yes | Permanently deletes one owned report and database-cascaded descendants |
| `POST /api/v1/auth/logout` | Public/idempotent | Yes | Revokes only the cookie's session when present |
| `POST /api/v1/resumes/extract` | Authenticated | Yes | Resume parsing and skill extraction |
| `POST /api/v1/matches/analyze` | Authenticated | Yes | Resume matching and embeddings; optional `save_analysis` persists the completed report |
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

### Optional match persistence

`POST /api/v1/matches/analyze` accepts multipart field `save_analysis`, a
boolean that defaults to `false`. Omitted or false preserves the existing
response shape and creates no Resume or Analysis rows. When true, the endpoint
uses the authenticated user from `get_current_user`, validates the existing
CSRF token, runs parsing and matching once, and passes the server-created
`MatchResponse` and minimal upload metadata to the persistence service.

A successful saved response adds:

```json
{"saved_analysis":{"id":"0ef8e6f2-5ab5-4ac2-9e4b-3bddcb9a1f38","created_at":"2026-12-18T10:30:00Z"}}
```

Persistence errors return a sanitized 503 for database unavailability or a
sanitized 500 for other failures; the response does not claim that an analysis
was saved. There are no automatic retries. Each explicit successful save
creates a separate history record until an idempotency key and database
constraint are added in a later schema step. Uploaded bytes, extracted text,
job descriptions, embeddings, and browser-provided scores are not persisted.

### Saved analysis history

`GET /api/v1/analyses?page=1&page_size=10` requires the active session cookie.
The endpoint derives ownership from the session and applies that owner to both
the count and page queries. It returns compact metadata newest first and does
not require CSRF because it is read-only. `page` must be at least 1 and
`page_size` must be between 1 and 50. Empty and out-of-range pages return an
empty `items` array. Responses include pagination metadata and use
`Cache-Control: no-store`.

Each item contains only the analysis UUID, job title, nullable overall match
score and skill coverage metrics, and creation timestamp. Snapshot JSONB,
resume metadata, user IDs, uploaded content, job descriptions, and embeddings
are not returned or loaded by the list query. Database errors return a
sanitized 503. The API never recalculates scores or invokes AI models.

### Retrieve one saved analysis

`GET /api/v1/analyses/{analysis_id}` accepts a UUID path parameter and
requires the active session cookie. The analysis lookup includes both the
requested analysis UUID and the authenticated user's UUID. A missing record
and a record owned by another user both return `404 Saved analysis not
found.`; malformed UUIDs return 422 and unauthenticated requests return 401.
The endpoint is read-only, rate limited under the existing analysis policy,
and responds with `Cache-Control: no-store`.

The response reconstructs only the approved v1 snapshot fields: scores and
nullable metrics, classified skill lists, skill-gap details, score weights and
contributions, safe experience/embedding metadata, warnings, disclaimer,
scoring version, and snapshot version. The original filename was deliberately
not saved and is not invented in the response. Raw JSONB, user/resume IDs,
resume or job text, and vectors are not returned. Unsupported or malformed
snapshots return a sanitized 500; database failures return a sanitized 503.
Retrieval does not rerun parsing, matching, embeddings, or AI generation.

### Delete one saved analysis

`DELETE /api/v1/analyses/{analysis_id}` requires an authenticated active
session and a valid session-bound CSRF token from a trusted Origin. A successful
delete returns an empty `204` response only after the database transaction
commits. Missing, non-owned, and already-deleted IDs return the same sanitized
404; malformed UUIDs return 422, and invalid CSRF/origin checks return 403.
Database errors return a sanitized 503. Responses use
`Cache-Control: no-store`, and the route shares the existing analysis IP and
account rate limits.

PostgreSQL cascades delete that analysis's recommendations, interview
sessions, questions, answers, and skill reviews. The operation does not delete
the user, session, or resume metadata. Resume metadata is retained even if it
becomes orphaned: deleting a resume can cascade to other analyses that share
it, and orphan cleanup is not part of this endpoint. A repeated request gets
404 because the analysis no longer exists.

Example:

```http
GET /api/v1/analyses/0ef8e6f2-5ab5-4ac2-9e4b-3bddcb9a1f38
```

```json
{
  "id": "0ef8e6f2-5ab5-4ac2-9e4b-3bddcb9a1f38",
  "created_at": "2026-12-18T10:30:00Z",
  "job_title": "Python Backend Developer",
  "overall_score": 35.0,
  "score_status": "partial",
  "scoring_version": "v1",
  "snapshot_version": 1,
  "candidate_skills": ["Python"],
  "required_skills": ["Python", "PostgreSQL"],
  "preferred_skills": [],
  "unclassified_skills": [],
  "matched_required_skills": ["Python"],
  "missing_required_skills": ["PostgreSQL"],
  "matched_preferred_skills": [],
  "missing_preferred_skills": [],
  "matched_unclassified_skills": [],
  "missing_unclassified_skills": [],
  "additional_candidate_skills": [],
  "total_matched_unique_skills": 1,
  "required_skill_coverage": 50.0,
  "preferred_skill_coverage": null,
  "semantic_similarity": null,
  "semantic_component": null,
  "effective_weights": {"required": 0.7, "preferred": 0.3},
  "weighted_contributions": {"required": 35.0},
  "experience": {"required_min_years": null, "required_max_years": null, "evaluated": false},
  "embedding": {"model_name": "synthetic-model", "dimension": null, "resume_chunks": null, "job_chunks": null, "available": false},
  "warnings": [],
  "disclaimer": "Synthetic example; not a hiring prediction.",
  "skill_gap_analysis": {
    "summary": {"total_required_skills": 2, "matched_required_count": 1, "missing_required_count": 1, "total_preferred_skills": 0, "matched_preferred_count": 0, "missing_preferred_count": 0, "unclassified_gap_count": 0, "total_unique_missing_skills": 1, "relevant_strengths_count": 1, "additional_skills_count": 0},
    "high_priority": [],
    "medium_priority": [],
    "review_priority": [],
    "relevant_strengths": ["Python"],
    "additional_skills": [],
    "category_analysis": {},
    "suggested_learning_order": ["PostgreSQL"],
    "limitations": []
  }
}
```

## Rate limits

Private analysis routes retain their configured IP-based policies and apply an
additional account-scoped budget using the same limit and window. The account
key is an HMAC pseudonym of the authenticated user's UUID. Registration and
login keep their existing IP/account controls. The current limiter is
in-memory and process-local; it does not coordinate across workers or survive
restarts. See [rate-limiting.md](rate-limiting.md) before deployment.

Read-only saved-analysis, recommendation and interview-session requests use a
separate `read_ip` budget. Opening history or a saved report therefore does not
consume the resume-analysis quota or the AI generation quotas. Mutations and
expensive generation routes retain their existing protections.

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

Authentication identifies the user and the match API can optionally save an
analysis. History listing, detail, and deletion are owner-scoped; future
updates must also include the authenticated `user.id` in their database predicate.
Never accept a client-supplied user ID as authority. For related records, use
ownership-aware joins or composite foreign keys so a record cannot be attached
to another user's parent. Return a consistent not-found response for absent
and not-owned record IDs. Keep cross-user PostgreSQL integration tests as
regression coverage for private history access and future management APIs.

## Deployment limitations

- Session cookies require HTTPS and `AUTH_COOKIE_SECURE=true` in production.
- Configure explicit trusted origins and credentialed CORS origins.
- Add shared rate-limit storage and a trusted-proxy policy before scaling.
- Protect operational diagnostics and logs.
- The match endpoint's optional save is not idempotent yet; repeated explicit
  saves can create separate history records.
- Frontend history and deletion screens are available for authenticated users.

## Saved recommendations and interview sessions

Saved preparation endpoints use the active user's database-backed session cookie. Mutations require the configured CSRF cookie/header pair and a trusted origin. The owner ID is never accepted from a request. Analysis, recommendation, interview-session and question operations are constrained to the current user. Private responses use `Cache-Control: no-store`.

Recommendation generation is `POST /api/v1/analyses/{analysis_id}/recommendations`; each successful save creates a new version. Listing and retrieval do not invoke Ollama. Interview generation is `POST /api/v1/analyses/{analysis_id}/interview-sessions` with JSON such as `{"difficulty":"intermediate","question_count":3,"include_answers":true}`. Answers are saved with `PATCH /api/v1/interview-sessions/{session_id}/questions/{question_id}` using the returned question UUID. Database failures use sanitized 503 responses, while missing and non-owned identifiers use equivalent 404 responses.
