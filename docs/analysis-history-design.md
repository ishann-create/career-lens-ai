# Persistent analysis history design

## Purpose and current state

This document describes the opt-in persistence for analysis reports,
recommendations, and interview practice. Steps 37.2 and 37.3 added the resume
and analysis repositories, snapshot mapper, and persistence service. Step
37.4 added an optional save flag to match analysis. No database schema or
migration was changed.

The repository contains SQLAlchemy models for nine tables and the initial
Alembic revision `cb4b029e4cdd`. The
revision file defines those tables, but this review does not connect to a
database and therefore does not claim that the revision is applied. The
existing `docs/database-design.md` still has status paragraphs that describe
authentication and migrations as absent; the repository now has cookie
authentication, protected workspace routes, and the initial revision. Treat
the code and migration file as the current implementation evidence until
those older status paragraphs are refreshed.

### What lives where today

| Area | Current behavior | Refresh / navigation impact |
| --- | --- | --- |
| Match analysis | `AnalysisProvider` keeps the `MatchAnalysisResponse` in React state and a ref. The original `File`, job description, and title are held in another ref. | Route changes keep this provider state; a full browser refresh or provider unmount loses it. |
| Recommendations | The provider keeps response, health, errors, and status in state. The recommendation client sends the original file and job details again. | Result is lost on refresh; generation currently needs the original in-memory file. |
| Interview | Provider state holds questions, difficulty, current index, written answers, practiced question IDs, revealed/viewed hints and sample answers, and generation state. | All practice data is lost on refresh. IDs are current response integers, not database UUIDs. |
| Skill review | Reviewed gap IDs are held in React state. | Review marks disappear on refresh. |
| Backend analysis | Resume parsing, skill extraction, matching, embeddings, recommendation generation, and interview generation run per request. `POST /api/v1/matches/analyze` can optionally save the server-generated result. | Unsaved analysis remains in memory; saved reports can be listed, retrieved, and deleted through the authenticated history API. |
| Backend persistence | User/session repositories, resume/analysis repositories, trusted snapshot mapping, analysis history and deletion, recommendation persistence, and interview session/answer persistence are implemented. | Saved match reports and preparation records are owner scoped; see the Step 39 contracts below. |
| Browser storage | The analysis flow uses React memory. Auth uses the HttpOnly session cookie and an in-memory CSRF token; analysis data is not put in localStorage/sessionStorage. | Refresh loses analysis state while the server session cookie may remain valid. |

The match response (`MatchResponse` / frontend `MatchAnalysisResponse`) is richer
than the scalar `analyses` columns: full classified skill lists, category gap
coverage, effective weights, weighted contributions, warnings, disclaimer,
and embedding metadata also need snapshot mappings. Conversely, the ORM has
durable IDs, owner links, version fields, and timestamps that are not present
in the current public response. Recommendations and interviews return
`available` and generation diagnostics that are not all represented as
columns; see the field mapping below.

### Existing security and persistence building blocks

- `get_current_user` authenticates the configured HttpOnly cookie against a
  non-revoked, unexpired PostgreSQL session and active user.
- State-changing workspace APIs use `require_authenticated_csrf`: a valid
  session plus trusted Origin, matching CSRF cookie/header, signature, expiry,
  and session binding. Reads use authentication but do not require CSRF.
- Workspace endpoints apply IP budgets and account budgets keyed from the
  authenticated user's UUID. Rate limiting is currently process-local.
- Database sessions are request-scoped. Services/repositories should commit
  one complete operation, roll back on any failure, and let the dependency
  close the session.
- Composite foreign keys already protect owner relationships in the schema.
  They are defense in depth; every query still must include the authenticated
  user's ID.
- Resume and analysis repositories plus the snapshot/persistence service are
  implemented. The match endpoint invokes them only for an explicit save.

## Recommended persistence workflow

### Analyze without saving; save only after an explicit action

Keep `POST /api/v1/matches/analyze` analysis-only by default. An explicit save
sets multipart `save_analysis=true` on that same request. The server parses
and matches once, builds its own validated snapshot, and persists that result
in the same request. The client never sends a score or snapshot that the
server treats as authoritative. On success, the existing match response adds
the saved analysis UUID and creation time.

This avoids persistence until the user asks, avoids a process-local cache
that breaks across workers, needs no Redis, and requires no extra temporary
data retention system. No idempotency key is supported yet; an explicit repeat
creates a separate analysis, and clients must not automatically replay a save
after an uncertain response. Do not use a signed client payload as a trusted
result or a Python in-memory cache as the reference store in a multi-worker
deployment.

| Approach | Trust and privacy | Performance / workers | Complexity | Decision |
| --- | --- | --- | --- | --- |
| Trust client-submitted score/snapshot | Client can fabricate match values; rejected. | Cheap but unsafe. | Low and unacceptable. | Never use. |
| Optional explicit save during analysis request | Server computes and persists its own result only when the user submits `save_analysis=true`. | One computation; stateless across workers. | Low. | **Implemented for Step 37.4.** |
| Recompute on a later Save request using original in-memory inputs | Server remains authoritative; no data persists before consent. | Usually two match computations; works across workers. | Requires a new save endpoint and repeat upload. | Not needed for current flow. |
| Short-lived server-side analysis reference | Exact already-computed result can be promoted without trusting client fields; temporary personal data exists before final save. | Avoids recomputation; DB-backed reference works across workers. A process-memory cache does not. | Requires draft schema, TTL cleanup, idempotent promotion, and retention controls. | Consider only if reprocessing cost is measured and material. |

### What to retain

Persist only after an authenticated user explicitly saves:

- Minimal resume metadata needed to label the report (file type, size,
  counts, and a sanitized display filename or generated label).
- Server-calculated match scores, skill lists, skill-gap analysis, score
  weights/contributions, scoring version, and safe display metadata.
- Validated final recommendation content and provenance, not raw model output.
- Validated question text plus the user's answer/progress state when the user
  starts an interview session.

Do not persist uploaded bytes, extracted/cleaned resume text, embedding
vectors, full Ollama prompts/responses, tokens, credentials, or raw exception
details. The original job description is not needed to render a saved report,
regenerate recommendations from saved score/gap data, or plan questions from
the saved analysis. Retaining it could reveal confidential target roles or
employer information. Do not store it by default. If later evidence shows a
feature requires exact job-description text, request explicit separate
consent, bound its length, define retention/deletion, and document that
deletion also affects backups.

`original_filename` can contain a person's name or employer. Prefer a
generated label such as `Resume upload` in persistence; if the original name is
retained, sanitize it and disclose that it is saved. A saved report, skills,
target title, recommendations, and practice answers are still personal data.
Show the retention/deletion policy at the Save action. Keep analyses opt-in;
do not persist an analysis as a side effect of simply viewing results.

## Existing database mapping

The current SQLAlchemy metadata and initial revision define these nine tables:
`users`, `user_sessions`, `resumes`, `analyses`, `recommendations`,
`interview_sessions`, `interview_questions`, `interview_answers`, and
`skill_reviews`. UUIDs are PostgreSQL-generated; timestamps use timezone-aware
`DateTime`; snapshot documents use PostgreSQL JSONB. This design reuses them
where possible.

### Match report to `resumes` and `analyses`

| API result | Existing column(s) | Notes |
| --- | --- | --- |
| `filename` | `resumes.original_filename` | Store a sanitized filename or generic label; never use it as an authorization value. |
| File type, byte size, page count, word count | `resumes.file_type`, `file_size_bytes`, `page_count`, `word_count` | Compute from the upload on the server. `page_count` is nullable for DOCX. Resume text and bytes are not columns. |
| Owner and stable IDs | `resumes.id`, `resumes.user_id`; `analyses.id`, `analyses.user_id`, `analyses.resume_id` | UUID PKs; user_id comes from `get_current_user`, never request input. Composite FK `(user_id, resume_id)` prevents linking another owner's resume. |
| `job_title` | `analyses.target_job_title` | Nullable, max 200 in request contract. No job description column. |
| `overall_score`, `score_status`, `scoring_version` | Same-named `analyses` columns | Scalars are authoritative; preserve `null` for an unavailable score and the exact scoring version. |
| Required/preferred coverage | `required_skill_coverage`, `preferred_skill_coverage` | Nullable 0–100 values. |
| Semantic values | `semantic_similarity`, `semantic_component` | Both nullable. Do not convert unavailable embeddings into zero. |
| Skill categories and matched/missing/additional lists | `analyses.skill_snapshot` JSONB | Include candidate, required, preferred, unclassified, matched, missing, and additional skill arrays plus the validated `SkillGapAnalysis` sections. Root must remain an object. |
| `total_matched_unique_skills` | `skill_snapshot` | No dedicated scalar column. |
| Effective weights and weighted contributions | `analyses.score_details` JSONB | Keep score scalar columns authoritative; use this object for algorithm inputs/contributions, not duplicate scalar scores. |
| `experience` | `analysis_metadata` JSONB | Current match response includes required year range and `evaluated`. No dedicated columns exist. Store only safe, validated fields. |
| `embedding` metadata | `analysis_metadata` JSONB | Model name, dimension, chunk counts, and available flag; never the vector values. |
| `warnings`, `disclaimer` | `analysis_metadata` JSONB | Safe display strings only. Do not put exception details or prompts here. |
| `snapshot_version` | `analyses.snapshot_version` | Current default 1; selects the Pydantic decoder for all analysis snapshot objects. |
| creation time | `created_at` | Server/database timestamp; timezone-aware. |

`ResumeExtractionResponse` also includes extracted/cleaned text and skills, but
it is an upload-time response, not a save schema. Never copy its text fields to
the database. Re-extract from a new upload only when the user explicitly
starts a new analysis/save operation.

### Recommendations to `recommendations`

| `RecommendationsResponse` / enclosing response | Existing column | Mapping |
| --- | --- | --- |
| `source` | `generation_source` | `ollama` or `rule_based_fallback`; keep the label exact. |
| `model` | `model_name` | Nullable safe model identifier only, not host or settings. |
| Assessment, improvements, learning roadmap, project ideas | `content` JSONB | Serialize only the validated final schema. No raw model text. |
| Generation time | `generation_time_seconds` | Nullable non-negative seconds. |
| Enclosing `warnings` | `warnings` JSONB | Safe user-facing warnings for the generated recommendation attempt. |
| `available` | Derived from `generation_source` | `true` only for `ollama`; fallback remains false. |
| `validation_status` | No dedicated column | Current public values map from trusted provenance (`validated` for Ollama; `fallback` for deterministic fallback). If future statuses must be retained independently, add a constrained column rather than overloading `content_version`. |
| Analysis relationship | `user_id`, `analysis_id` | Composite FK references `(analyses.user_id, analyses.id)` with cascade. Each regeneration is a new immutable row. |
| Snapshot schema | `content_version` | Version of JSON content shape, not an AI model version. |

For a saved analysis, recommendation generation can reconstruct the needed
allowlisted match and gap inputs from `analyses` snapshots; current
`build_allowlisted_input` excludes raw resume/job text. Persist a new
recommendation only after model output passes existing validation, or persist
the deterministic fallback with an honest source label. Listing the analysis
does not call Ollama.

### Interview generation and progress to session/question/answer rows

| Interview response/state | Existing column(s) | Mapping |
| --- | --- | --- |
| Session identity/owner | `interview_sessions.id`, `user_id`, `analysis_id` | Composite owner FK to analysis; all APIs scope by owner. |
| Difficulty, requested count, generated count, include answers | `difficulty`, `question_count`, `generated_question_count`, `include_answers` | Store exact selected difficulty and counts. Generated may be below requested only if the existing response contract permits it; DB check prevents exceeding requested. |
| Source, model, generation time, warnings | `generation_source`, `model_name`, `generation_time_seconds`, `warnings` | Persist safe provenance and public warnings only. |
| Session status and completion | `practice_status`, `created_at`, `updated_at`, `completed_at` | `in_progress`, `completed`, or `abandoned`; set completion timestamp consistently. |
| Sample-answer validation summary | `sample_answer_status` | Existing constrained column supports `not_requested`, `not_started`, `passed`, `partial`. |
| Question response integer `id` | `interview_questions.position` | Public ID is 1-based position in this response. Map to DB UUID internally; on restore, rebuild the existing API response ID from position. Never treat position as a globally unique identifier. |
| Category, skill, skill status, question, hint, sample answer | Same-named `interview_questions` fields | Immutable, validated question snapshot; `skill_name`, hint and sample answer may be null as allowed by model. |
| Written response and practice flags | `interview_answers.answer_text`, `is_practiced`, `hint_viewed`, `sample_answer_viewed` | One row per question; create on first state change. Null answer supports spoken-only practice. |
| Answer timestamps | `created_at`, `updated_at` | Timezone-aware server timestamps. |
| Diagnostics | No full diagnostics column | Do not persist internal attempt counts, exception class/reason, token counts, or raw traces by default. Public `warnings` and `sample_answer_status` are sufficient. |

Questions and answers are owned through question → session → analysis → user.
Every read/write must join or otherwise constrain the whole chain to the
authenticated owner. Existing cascades remove questions/answers when their
parent session is deleted and remove sessions when an analysis is deleted.
`skill_reviews` already stores an analysis-scoped normalized key, name, and
nullable reviewed timestamp.

### Schema gaps to resolve before migrations

The existing tables cover the core saved report and practice lifecycle. A
small number of changes would make the requested product behavior robust:

1. Add a nullable client-generated `idempotency_key` UUID to `analyses` and a
   unique constraint on `(user_id, idempotency_key)`. This protects a Save
   retry after a lost response from creating duplicates. The server still
   recomputes and validates the result; the key is not data authority. Define
   key reuse behavior (same key and same request returns the original saved
   result; same key with a different request returns 409).
2. Add a small positive `state_version` integer to `interview_sessions` (or
   answer rows if updates are strictly per-question) if the API uses
   optimistic concurrency. Each accepted update increments it; clients send
   the version they edited and get 409 on stale writes. Alternatively, use a
   parent-row `SELECT FOR UPDATE` transaction and document serialized updates.
3. Consider an explicit versioned `recommendation` decoder. The existing
   `content_version` already supports this; no new column is required.
4. There is no dedicated `validation_status` column for recommendations.
   Derive the current value from source or add a constrained column only if
   product semantics expand.
5. There is no persisted original job description by design. No schema change
   is recommended for it.

No change is needed to add analysis ownership or recommendation/interview
ownership: the existing composite foreign keys already enforce matching
`user_id` parent relationships. The current `interview_answers` shared
primary/foreign key is intentional. Do not add another UUID to answers.

## API contract proposal

All private endpoints require the session cookie. GETs need no CSRF token;
POST/PATCH/DELETE require the existing signed CSRF cookie/header and trusted
Origin. Never accept an owner ID in a body, path, or query parameter. All
private lookups include the authenticated `user.id`; return the same 404 for
missing and non-owned records. Use `Cache-Control: no-store` on private
responses.

### Save and browse analyses

The implemented optional save uses the existing
`POST /api/v1/matches/analyze` endpoint. It accepts multipart `file`,
`job_title`, `job_description`, and `save_analysis` (boolean, default
`false`). With false or omitted, the existing response is unchanged and no
records are written. With true, the server parses and matches once, then
passes its validated match response and minimal resume metadata to the
persistence service. A successful response retains the existing match fields
and adds:

```http
POST /api/v1/matches/analyze
Content-Type: multipart/form-data
```

`save_analysis=true` is an explicit user action. The endpoint remains
authenticated, CSRF protected, and subject to the existing IP and account
rate limits. The authenticated user's ID comes from the server session, never
from the form. The service does not call matching, embedding, or AI services
again.

```json
{
  "filename": "resume.pdf",
  "overall_score": 72.5,
  "score_status": "partial",
  "saved_analysis": {
    "id": "0ef8e6f2-5ab5-4ac2-9e4b-3bddcb9a1f38",
    "created_at": "2026-12-18T10:30:00Z"
  }
}
```

The save path returns the normal matching response with this metadata only
after the transaction commits. Invalid multipart booleans return 422. A
database outage returns sanitized 503; other persistence failures return a
sanitized 500, with no saved ID. It does not automatically retry. There is no
idempotency column yet, so repeated explicit saves create separate records;
safe retry deduplication requires a future unique constraint and key contract.
Resume bytes/text, job description, embedding vectors, password/session data,
and the original filename are not stored.

`GET /api/v1/analyses?page=1&page_size=10` — implemented owner-only page,
newest first, with `page >= 1` and `page_size` from 1 to 50. Both the item
query and count query are scoped to the authenticated user. The database
selects only summary columns and applies `LIMIT`/`OFFSET`; a requested page
beyond the last page returns an empty list. The response contains the analysis
UUID, job title, nullable overall match score, nullable required and preferred
skill coverage, and creation timestamp, plus page/count/navigation metadata.
It omits snapshots, user/resume IDs, resume metadata and recommendation/session
indicators. The endpoint uses the existing IP/account rate budget and sends
`Cache-Control: no-store`. A cursor-based contract may be considered later if
real history sizes show offset pagination to be insufficient.

```json
{
  "items": [
    {"id":"0ef8e6f2-5ab5-4ac2-9e4b-3bddcb9a1f38","job_title":"Python Backend Developer","overall_match_score":72.5,"required_skill_coverage":80.0,"preferred_skill_coverage":null,"created_at":"2026-12-18T10:30:00Z"}
  ],
  "page": 1,
  "page_size": 10,
  "total_items": 1,
  "total_pages": 1,
  "has_next": false,
  "has_previous": false
}
```

`GET /api/v1/analyses/{analysis_id}` — implemented owner-only detail route.
It returns the original score and the validated, allowlisted v1 skill,
scoring, experience, embedding metadata, warning, and skill-gap fields, plus
the analysis ID, timestamp, and snapshot/scoring versions. It does not return
the original filename because that value is intentionally not retained, and
it never returns unrestricted JSONB or private user/resume identifiers. The
repository predicate contains both analysis and owner UUID. Missing and
non-owned records share the same 404; malformed IDs return 422, unsupported
or malformed snapshots return a sanitized 500, and database failures return
503. It does not rerun parsing, matching, embeddings, or AI models. The DTO
preserves the existing result component fields; a future frontend adapter can
provide any presentation-only filename label without claiming it came from
the saved report.

`DELETE /api/v1/analyses/{analysis_id}` — implemented owner-scoped transaction.
It requires authenticated CSRF and deletes the Analysis row with a predicate on
both the analysis UUID and session-derived owner UUID. PostgreSQL cascades to
recommendation attempts, interview sessions, questions, answers, and skill
reviews. Resume metadata is retained even when it becomes orphaned. Deleting a
Resume is unsafe here because its FK cascades to every analysis that uses it,
including other reports; no orphan-resume cleanup is implemented. A committed
delete returns an empty 204; missing, non-owned, and repeated deletes share a
404. Invalid CSRF/origin returns 403, malformed UUID returns 422, and database
failure returns sanitized 503 after rollback. The user, authentication
sessions, other analyses, and other users remain untouched.

### Recommendations

`POST /api/v1/analyses/{analysis_id}/recommendations` generates from the
trusted saved analysis/gap snapshot, not user-supplied scores and not a new
resume upload. Persist only the validated result, including explicit fallback
source. 201 with `{id, source, created_at, recommendations, warnings}`; 404
for missing/non-owned analysis; 429/503 as appropriate. Apply the existing
recommendation rate policies. Duplicate clicks should use an idempotency key
or client in-flight guard; intentional regeneration creates a new attempt.

`GET /api/v1/analyses/{analysis_id}/recommendations` returns the owner's
saved attempts newest first, with optional bounded cursor pagination. `GET
/api/v1/recommendations/{recommendation_id}` can be added only if direct item
access is needed; it must join through analysis ownership. Neither read calls
Ollama. A report details response may combine the saved match snapshot with a
selected recommendation to match the existing frontend composite response.

### Interview sessions and answers

`POST /api/v1/analyses/{analysis_id}/interview-sessions` accepts difficulty,
question count, and include-answers only. It loads the trusted analysis and
gap snapshots, generates once, validates, then in one transaction saves the
session and ordered question rows. It does not need a resume re-upload or raw
job description. 201; 401/403; 404; 422; 429; 503. Record fallback honestly.

`GET /api/v1/interview-sessions?status=in_progress&limit=20&cursor=...`
lists resumable sessions for the owner. `GET
/api/v1/interview-sessions/{session_id}` returns the immutable saved questions
and answer/progress state, ordered by `position`. It does not generate new
questions.

`PATCH /api/v1/interview-sessions/{session_id}/questions/{question_id}` saves
an answer and/or progress flags. Example:

```json
{
  "answer_text": "I would first inspect the query plan and the relevant indexes.",
  "is_practiced": true,
  "hint_viewed": true,
  "sample_answer_viewed": false,
  "state_version": 3
}
```

Return the updated answer state and new `state_version`; stale versions return
409 without overwriting newer edits. Validate a bounded answer size. The
question lookup must join session → analysis and constrain the authenticated
owner. If all generated questions are practiced, atomically set `completed`
and `completed_at`; if a completed session is resumed, explicitly reopen it
and clear `completed_at`. Do not re-run question generation.

The interview API should define stable question response IDs. Existing
integer IDs 1..N can remain as `position` in a session response, while
write requests use the UUID question ID or a clearly documented position
route. Prefer UUIDs in new persistent-session DTOs to avoid confusing
per-session position with a global identifier.

`POST /api/v1/interview-sessions/{session_id}/resume` may explicitly mark a
completed session in progress and return the unchanged questions/state; an
unfinished session can simply be fetched with GET. Do not create another
session unless the user chooses a new question set.

## Ownership, transactions, and privacy rules

1. Get the user only from `Depends(get_current_user)`. Never accept `user_id`
   from clients or trust IDs as proof of access.
2. Put `user_id == current_user.id` in the initial repository query. For
   nested rows, scope with an ownership join in the same query; do not first
   load by child UUID and then assume its parent is safe.
3. Return indistinguishable 404 responses for missing and not-owned private
   resource IDs. Do not reveal whether another account owns an ID.
4. Use one transaction for a saved report's Resume metadata + Analysis;
   one for interview session + questions; and one for each answer/progress
   update. On exceptions roll back and return a sanitized error. A lost commit
   response is handled with idempotency, not by guessing whether insert worked.
5. Use the analysis idempotency unique constraint to resolve concurrent save
   requests. For interview writes, use state version optimistic concurrency or
   a parent-row lock. Do not silently last-write-wins on stale answer edits.
6. Preserve existing session expiry/revocation checks, CSRF validation,
   per-IP/account rate limits, trusted-origin rules, and `no-store` responses.
   Do not add authentication tokens to URLs or browser storage.
7. Account deletion cascades through all saved data. Analysis deletion should
   remove dependent recommendations, interviews, questions, answers and skill
   reviews in the same database transaction. Resume metadata can be removed
   once no analyses reference it. Publish retention and backup deletion
   timelines before launch.
8. Do not log answer text, resume text, job descriptions, files, session
   tokens, SQL bind values, model prompts/responses, or complete snapshots.

## Snapshot stability and saved report rendering

Use explicit Pydantic snapshot models, for example
`AnalysisSnapshotV1`, `RecommendationContentV1`, and
`InterviewQuestionSnapshotV1`. Validate before insert and again on read.
Persist `snapshot_version` separately from `scoring_version`: the first
versions the JSON field layout, while the second identifies the score
algorithm. A version bump must include a reader for old records or an explicit
data migration. Never silently reinterpret old score values under new rules.

Saved views use snapshots only. They do not run matching, embeddings, Ollama,
or resume parsing. Unsupported/corrupt snapshots should produce a safe
unavailable response and an opaque internal diagnostic ID, not fabricated or
partially reconstructed scores. Internal vectors are never returned. Saved
recommendations display their original `source`, model label, warnings, and
validated content. An interview session restores original question text,
order, difficulty, answer text, practice flags, and hint/sample-answer viewed
flags.

## Frontend architecture

Keep data contracts and requests separate from components so a future Figma
redesign only replaces presentation:

- Add `frontend/src/types/analysisHistory.ts` for compact history items,
  snapshot detail DTOs, cursors, recommendations, sessions, answer updates,
  and error states. Mirror versioned public DTOs, not SQLAlchemy models.
- Add API modules such as `src/api/analysisHistory.ts`,
  `src/api/savedRecommendations.ts`, and `src/api/interviewSessions.ts`.
  Reuse the shared Axios client, cookie credentials, CSRF memory token, and
  existing 401/403/429/503 mapping. Never put session/CSRF values in storage.
- Add a small history query/state hook or context keyed by analysis ID. Keep
  persistence state (`unsaved`, `saving`, `saved`, `error`) separate from the
  analysis response and component state. Deduplicate concurrent Save clicks
  and reuse one idempotency key for retries of the same save intent.
- Add a Save Analysis button to results with a clear privacy notice, loading,
  success indicator, retryable error, and disabled state while saving. A
  successful response replaces the in-memory report with the canonical
  server snapshot.
- Add `/history` with loading/error/empty states, newest-first cards, cursor
  pagination, and accessible delete confirmation. Add `/history/:analysisId`
  for a saved report. Reuse existing result sections with a read-only DTO
  adapter; do not rerun the model to display a saved result.
- Add recommendation history/detail UI only if users need multiple attempts;
  a saved report can initially display its latest validated attempt.
- Add saved-session resume UI. Fetch saved questions and progress, then
  hydrate the interview practice view without calling generation. Preserve
  local answer edits while requests are pending; handle 409 by refetching and
  asking the user to reconcile stale state.
- On auth expiry (401), clear user-scoped in-memory history and route to login
  using the existing auth behavior. Preserve 403 CSRF, 404, 409, 429 and 503
  as distinct recoverable cases.

Initial analysis remains available when the user does not save. Existing
React-only practice can remain usable for an unsaved report, with an explicit
message that it will not resume after refresh until the user saves the
analysis/session.

## Testing strategy

### Unit and API tests with synthetic sessions

- Snapshot builders map every `MatchResponse` field to the intended scalar or
  JSONB path and never include resume text, job description, vectors, prompts,
  or auth secrets.
- Pydantic readers accept supported versions and reject malformed, oversized,
  unknown-version, or invalid score values safely.
- Save recomputation uses the server's match service; tampered client score
  fields are rejected as unexpected request fields or ignored because no
  such request schema exists.
- Repeated same idempotency key returns one analysis; same key/different
  request returns 409; concurrent inserts are resolved by the DB unique key.
- Repository tests verify owner predicates for list/detail/delete and nested
  recommendation/session/question/answer reads. Missing and other-user IDs
  both return 404.
- Test 401 expired/revoked sessions; 403 missing/mismatched/session-unbound
  CSRF; 422 invalid save/interview/answer input; 429 correct IP/account
  budgets; 503 sanitized DB failure; and rollback of partial transactions.
- Test keyset pagination boundaries, stable ordering for equal timestamps,
  cursor validation, maximum page size, and no cross-user rows.
- Test recommendation generation from saved snapshots without a resume file,
  persistence only after validation, honest fallback source, and retrieval
  without calling Ollama.
- Test interview session/question creation transaction, answer upsert,
  practice/hint/sample-answer flags, state-version conflicts, completion,
  continuation, and restore without calling the generator.
- Test deletion cascades, optional Resume metadata cleanup, and unrelated
  users/reports remaining intact.

### Isolated PostgreSQL integration tests

Use only the existing opt-in isolated test database guard. Verify actual
composite ownership FKs, unique idempotency key races, JSONB encode/decode,
timestamp timezone handling, foreign-key cascades, transaction rollback,
and concurrent answer version updates. Normal unit tests must remain offline;
do not use the development database. Test migration upgrade/downgrade only on
the disposable integration database under existing safety checks.

## Incremental implementation roadmap: Steps 37.2–37.13

| Step | Focus | Suggested files and outcome |
| --- | --- | --- |
| **37.2** | Resume and analysis repositories | Add typed internal persistence inputs, privacy-limited Resume metadata creation, owner-scoped Analysis CRUD/count/list operations, bounded pagination, unit tests, and opt-in PostgreSQL repository tests. No route or schema change. |
| **37.3** | Snapshot mapping and persistence service | Map the trusted `MatchResponse` created by backend analysis into a versioned allowlisted snapshot, then atomically save it with minimal resume metadata. Add unit and opt-in PostgreSQL tests. No API route. |
| **37.4** | Optional authenticated save | Extend `/api/v1/matches/analyze` with `save_analysis`; preserve the default response, save server-generated snapshots atomically, and test auth, CSRF, rate limits, privacy, rollback, and opt-in PostgreSQL persistence. |
| **37.5** | Schema delta and idempotency | Before promising retry deduplication, review whether `Analysis.idempotency_key` is needed. Add it only with a reviewed forward migration; add interview `state_version` before optimistic answer updates. |
| **37.6** | Recommendation and interview repositories | Add `repositories/recommendations.py` and `interviews.py` with owner-scoped persistence for validated snapshots; add unit and isolated PostgreSQL tests. |
| **37.7** | History reads and deletion | Add bounded keyset pagination, detail DTO decoding, and transactional owner-scoped DELETE. Add API tests for 404 parity and cascades. |
| **37.8** | Save UI and client contracts | Add analysis-history TypeScript types/API service, save state to analysis context, button/indicator on results, duplicate-click guard and privacy copy. |
| **37.9** | History pages | Add `/history` and `/history/:analysisId`, empty/loading/error states, cursor pagination, delete confirmation, and render stored snapshots without model inference. |
| **37.10** | Persist recommendation attempts | Generate from trusted saved analysis/gap snapshot, validate, then insert immutable recommendation; add attempt retrieval and fallback/source tests. |
| **37.11** | Persist interview question sets | Generate from the saved analysis, insert session/questions transactionally, and add owner-only list/detail APIs. No resume upload or regeneration to restore a session. |
| **37.12** | Persist answers and restore practice | Add answer/progress PATCH with size checks and concurrency control, completion state, resume endpoint/behavior, and frontend hydration that preserves existing practice state. |
| **37.13** | Hardening and rollout | Run ordinary and opt-in DB tests, verify privacy/logging/retention, document backup deletion and account deletion, rate limits, monitoring, migration rollback plan, and staged feature rollout. |

The initial Alembic revision file already exists. Before any future migration,
first check
whether it has been applied in the intended target environment. Never rewrite
an applied revision; use a new forward migration for the small schema delta.

## Architecture at a glance

```mermaid
flowchart LR
    Browser[React workspace: in-memory unsaved analysis] -->|Analyze only| MatchAPI[Protected match API]
    MatchAPI --> Engine[Parse, match, score, skill gaps]
    Engine -->|Response only; no persistence| Browser
    Browser -->|Explicit Save: original file and job fields + idempotency key| SaveAPI[Protected save API]
    SaveAPI --> Engine
    Engine -->|Server-built validated snapshot| Repo[Owner-scoped repository]
    Repo --> DB[(PostgreSQL: resumes + analyses)]
    Browser -->|Generate from saved analysis ID| GenAPI[Recommendation / interview APIs]
    GenAPI --> Repo
    GenAPI --> DB
    Browser -->|History GET / DELETE| HistoryAPI[Owner-scoped history API]
    HistoryAPI --> Repo
```

```mermaid
erDiagram
    USERS ||--o{ RESUMES : owns
    USERS ||--o{ ANALYSES : owns
    RESUMES ||--o{ ANALYSES : source_metadata
    ANALYSES ||--o{ RECOMMENDATIONS : snapshots
    ANALYSES ||--o{ INTERVIEW_SESSIONS : starts
    INTERVIEW_SESSIONS ||--|{ INTERVIEW_QUESTIONS : contains
    INTERVIEW_QUESTIONS ||--o| INTERVIEW_ANSWERS : tracks
    ANALYSES ||--o{ SKILL_REVIEWS : tracks
```

The composite ownership foreign keys already present in SQLAlchemy models
must be preserved in any new migration. All rows under a report remain
private to its owner, and model-derived content is immutable historical data
rather than a reason to rerun AI on every history view.

## Step 37.2 repository layer

The initial repository layer is implemented in
`backend/app/repositories/resumes.py` and
`backend/app/repositories/analyses.py`. Resume creation accepts only validated
file metadata; it stores a generic filename and never accepts file bytes or
extracted text. Analysis creation accepts a typed `AnalysisCreateData`
snapshot intended to be assembled by trusted backend services from server
results. It does not accept a browser-provided score dictionary. Both create
operations add and flush but do not commit, so the save service commits Resume
metadata and Analysis together or rolls them back together.

Detail, list, count, ownership-check, and delete operations include the owner
UUID in their database predicates. A history list selects summary columns
only and orders by `(created_at DESC, id DESC)`. It supports a validated
timestamp/UUID keyset cursor and bounded offset for internal compatibility;
the future public history API should expose keyset pagination because offsets
can shift when new analyses are inserted. Delete removes only the owned
Analysis row and lets the existing database cascades remove its descendants;
it intentionally retains Resume metadata for now. A later service can decide
when an unreferenced resume metadata row should be deleted. Step 37.2 itself
added no HTTP route.

Unit tests use synthetic data and mocked sessions. Opt-in PostgreSQL tests
reuse the existing isolated database fixture, which uses the dedicated test
database and rolls the outer transaction back. The ordinary test run does
not connect to PostgreSQL. No migration or route is part of this step.

## Step 37.3 persistence service

`backend/app/services/analysis_snapshots.py` maps the backend-generated
`MatchResponse` into `AnalysisCreateData` using an explicit field allowlist.
It preserves the title, score and score status, scoring version, all
classified/matched/missing skill lists, skill-gap report, nullable metrics,
weights/contributions, supported experience requirements, safe embedding
metadata, warnings, and disclaimer. The snapshot layout uses version 1.
It omits the input filename, original resume content, job description,
embedding vectors, prompts, and arbitrary response fields. Snapshot values
are validated and JSON-compatible before a repository writes them.

`backend/app/services/analysis_persistence_service.py` accepts a trusted UUID
owner, validated resume metadata, and a server-created `MatchResponse`; it
does not accept request objects, browser JSON, user IDs from a request body,
or resume IDs. It creates the generic-labeled Resume row, then the Analysis
row, flushes for generated identifiers, and commits both in one transaction.
It reuses SQLAlchemy's current transaction so an authentication read that
already autobegan the transaction does not cause a nested `begin()` error.
Before writing, it refuses to commit if the session already has unrelated
pending ORM changes. Callers must use it at the save operation's unit-of-work
boundary and must not stage unrelated raw SQL writes on that session. The
caller still owns and closes the session. On a write or commit failure it
rolls back and raises a typed, sanitized service exception. It returns a
detached result containing UUIDs and selected scalar metadata, not ORM rows.

This service creates the Resume row itself, so there is no client-selectable
resume reference whose owner could be forged. Both rows receive the same
trusted owner UUID, and the existing composite foreign key provides a second
database-level ownership check. No reliable duplicate-save token or unique
constraint exists in the current schema. Repeated explicit saves therefore
create distinct history items; do not add a check-then-insert duplicate rule
based on title or score. Step 37.5 should add and review an owner-scoped
idempotency key constraint before the API promises retry deduplication.

The service does not run matching, embeddings, or AI. The match API obtains
its report from server-side analysis in the save request and passes that result
directly to the service; it never accepts client-submitted scores or snapshots.
Keep rate limits, CSRF checks, and authenticated owner derivation at the API
boundary. History listing, detail retrieval, and deletion are implemented as
owner-scoped endpoints. Persistent recommendation and interview workflows are
implemented in Step 39 below.

## Step 39: persistent recommendations and interview practice

Career guidance uses only the validated saved analysis snapshot. It contains the server-calculated score, required/preferred skill groups and gap metadata needed by the existing recommendation and question services. The original resume, extracted text, uploaded bytes, job description and embeddings are not required or retained for these operations. Unsupported snapshot versions return a controlled conflict instead of fabricated input.

### Recommendation endpoints

| Method and path | Behavior |
| --- | --- |
| `POST /api/v1/analyses/{analysis_id}/recommendations` | Generate and save a new immutable version. Returns 201. |
| `GET /api/v1/analyses/{analysis_id}/recommendations` | List up to 50 newest versions without calling the model. |
| `GET /api/v1/recommendations/{recommendation_id}` | Retrieve one owner-scoped version. |
| `DELETE /api/v1/recommendations/{recommendation_id}` | Delete one version. Returns 204. |

Stored JSONB content is validated against `RecommendationsResponse` on read. The source remains `ollama` or `rule_based_fallback`; fallback output is never presented as AI output. Regeneration creates another row, leaving previous versions intact. A failed persistence operation does not report a successful save.

### Interview endpoints

| Method and path | Behavior |
| --- | --- |
| `POST /api/v1/analyses/{analysis_id}/interview-sessions` | Generate once from saved analysis data, then save the session and ordered questions atomically. |
| `GET /api/v1/analyses/{analysis_id}/interview-sessions` | List sessions for that report, newest first. |
| `GET /api/v1/interview-sessions/{session_id}` | Restore saved questions and answer state without generation. |
| `PATCH /api/v1/interview-sessions/{session_id}/questions/{question_id}` | Upsert answer and practice/reveal flags using the question UUID. |
| `POST /api/v1/interview-sessions/{session_id}/resume` | Reopen a completed session without regenerating questions. |
| `POST /api/v1/interview-sessions/{session_id}/complete` | Mark the session completed with a UTC timestamp. |
| `DELETE /api/v1/interview-sessions/{session_id}` | Delete the session and its cascaded questions and answers. Returns 204. |
| `GET /api/v1/preparation/recent` | Return a single owner-scoped dashboard summary. |

All private reads return `Cache-Control: no-store`. Mutations require the existing authenticated CSRF and trusted-origin checks. The session is the only source of owner identity. Missing and non-owned IDs share the same 404 response. Database errors roll back and return a sanitized 503.

Question rows are immutable after generation. Answer state is upserted by the question's shared primary key, preventing duplicate autosave rows. The current session model has no dedicated cursor or optimistic-version column. Resume therefore selects the first unpracticed question from persisted flags. A future schema revision is needed to retain an exact cursor when a user navigates without marking questions practiced or to reject stale concurrent edits instead of serializing updates with a row lock.

Generated recommendations and written answers are personal data. The saved report screen explains that they remain until the user deletes them or the parent analysis. Analysis deletion cascades to recommendations and interview sessions.
