# CareerLens AI database design

## Purpose and current state

This document records the relational data model for CareerLens AI. The nine
SQLAlchemy model classes exist and are registered in shared metadata. Cookie
authentication, optional saved-analysis persistence, history listing/detail,
and owner-scoped deletion are implemented. The initial Alembic revision exists, but whether it is applied
depends on the target database; this document does not connect to PostgreSQL.

The application database is `career_lens`, inside the existing PostgreSQL
database. The existing `app.db.base.Base` defines consistent constraint
naming. Model metadata stays schema-neutral; the application engine maps its
default schema to configured `DB_SCHEMA`, and Alembic uses that schema as
PostgreSQL's only application `search_path` entry and keeps its version table
there. Alembic autogeneration excludes its own version table by name in both
default-schema and explicitly qualified representations, while reflection
remains limited to the configured application schema.

### What current APIs and frontend actually hold

| Feature | Current contract and data lifetime |
| --- | --- |
| Resume extraction | `POST /api/v1/resumes/extract` accepts a PDF/DOCX and returns its filename, page/word/character counts, extracted and cleaned resume text, and skills. Upload processing is in memory and closes the file. The response includes sensitive raw text, but the backend does not save it. |
| Job analysis | `POST /api/v1/jobs/analyze` accepts job title and description and returns the original and cleaned description, skills, experience range, counts, and embedding metadata. This is also computed in memory. |
| Match analysis | `POST /api/v1/matches/analyze` accepts a resume file plus job description/title. `MatchResponse` contains skill lists, nullable component scores, weighted score metadata, skill-gap analysis, warnings, embedding metadata, filename, and disclaimer. It does not return the resume text or vector values. |
| Recommendations | `POST /api/v1/recommendations/analyze` also requires the original resume file and job description/title. It returns the match report and a validated AI or rule-based recommendation result. |
| Interview generation | `POST /api/v1/interviews/generate` requires the original resume file and job description/title plus difficulty, requested question count, and whether answers are included. It returns questions and safe generation diagnostics. |
| Browser session | `AnalysisProvider` stores the `File`, job description/title, match result, recommendation response, interview response, difficulty, typed answers, practice flags, viewed hints/answers, and skill-review IDs in React state/refs. It does not use browser storage. Refreshing or unmounting the provider loses this state. |

Recommendation regeneration and interview generation currently submit the
original file and job description again; this is visible in the frontend API
clients and FastAPI multipart routes. Persisting a file is not required by the
future data model: a new authenticated endpoint can load a user's saved
validated analysis snapshot and pass its score/skill data to the existing
recommendation and interview services. The current endpoints would need to be
adapted to accept an `analysis_id` for that workflow. Recomputing a fresh match
from source documents would still require re-uploading them unless the user
explicitly opts into secure file retention.

### Persisted, temporary, and derived data

**Persist after authentication and explicit product consent:** account fields,
hashed session tokens, resume metadata, an immutable analysis snapshot,
validated recommendation attempts, interview question sets and resumable
practice state, and skill-review state.

**Keep temporary by default:** uploaded PDF/DOCX bytes, extracted and cleaned
resume text, the full job description, embedding vectors, raw Ollama prompts and
responses, request controllers, transient form state, and internal diagnostic
details. Do not put these in database JSONB or application logs. The current
resume upload service already reads and processes documents in memory.

**Derived but snapshotted for historical accuracy:** skill coverage,
semantic score component, weighted score, skill gap priorities, learning order,
and recommendation/interview content. Historical scores must remain tied to
their scoring version; they should not be silently recalculated when the
algorithm changes. An analysis snapshot is therefore an immutable record of a
past computation, while a future new analysis creates a new row.

## Design conventions

- Use PostgreSQL native `UUID` identifiers, represented by SQLAlchemy
  `sqlalchemy.dialects.postgresql.UUID(as_uuid=True)`. Generate them with
  PostgreSQL's `gen_random_uuid()` server default (available without adding an
  extension on supported PostgreSQL versions), including PostgreSQL 19.
- Use `TIMESTAMPTZ` (`DateTime(timezone=True)`) and UTC `now()` server defaults.
- Use PostgreSQL `JSONB` (`JSONB`) only for validated, versioned snapshots and
  small safe warning lists. Frequently filtered values remain ordinary columns.
- Use explicit constraint names following the conventions in `app.db.base`;
  explicitly name composite constraints where the existing convention would
  otherwise produce ambiguous names.
- Keep the Base metadata schema-neutral. Online connections set
  `search_path` to `career_lens`; Alembic reflects only that default schema, so
  unqualified model metadata matches it. The version table remains explicitly
  qualified as `career_lens.alembic_version`.
- Use `ON DELETE CASCADE` along the user's data ownership tree so account,
  resume, or analysis deletion removes dependent data. The analysis API deletes
  one owner-scoped Analysis and relies on these database cascades for its
  dependent rows; it deliberately retains Resume metadata.

## Relational model

The proposed design uses the nine requested tables. No additional job or skill
catalog table is justified by current contracts: job descriptions are supplied
per analysis and skills come from the existing application dictionary. The
user and session tables support the implemented cookie-based authentication.
Workspace APIs require an active session. The match endpoint can optionally
persist a validated analysis snapshot; analysis history listing, detail, and
owner-scoped deletion use the active session identity.

### `users`

Purpose: account identity and password verifier.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; server default `gen_random_uuid()` |
| `full_name` | `VARCHAR(150)` (`String(150)`) | NOT NULL; trim and validate in API |
| `email_normalized` | `VARCHAR(320)` (`String(320)`) | NOT NULL; application stores trimmed lowercase address |
| `password_hash` | `VARCHAR(255)` (`String(255)`) | NOT NULL; PHC-formatted password hash only |
| `is_active` | `BOOLEAN` (`Boolean`) | NOT NULL; default `true` |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; default `now()` |
| `updated_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; default `now()`; SQLAlchemy `onupdate=now()` |

Constraints/indexes: PK `id`; unique `email_normalized` (case-insensitive
uniqueness is enforced by storing a normalized lowercase value and making that
column unique); CHECK `email_normalized = lower(email_normalized)` and non-empty
trimmed name/email. No extra email index is needed because the unique
constraint creates one. Passwords are never stored in plaintext. Prefer a
memory-hard password hashing scheme such as Argon2id with unique salts; never
use reversible encryption or a fast general-purpose hash for passwords.

Ownership/deletion: user is the root owner. Deleting a user cascades through
all owned data. `updated_at` is ORM-managed with SQLAlchemy `onupdate=now()`;
direct SQL updates must set the timestamp themselves because no database
trigger is installed.

### `user_sessions`

Purpose: revocable, expiring authenticated sessions.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; FK to `users.id` |
| `token_hash` | `BYTEA` (`LargeBinary(32)`) | NOT NULL; SHA-256 digest of a random opaque token, exactly 32 bytes |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |
| `expires_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; must be after creation |
| `revoked_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NULL until revoked |

Constraints/indexes: unique `token_hash`; CHECK `octet_length(token_hash) = 32`,
`expires_at > created_at`, and `revoked_at IS NULL OR revoked_at >= created_at`.
Index `(user_id, expires_at)` for session listing/cleanup; an expiry cleanup
index may be added if measured volume justifies it. The unique token hash index
supports token lookup and needs no duplicate index.

Security strategy: login issues high-entropy opaque tokens only in configured
`HttpOnly`, appropriately `SameSite` cookies (`Secure` is required in
production). The database stores only the digest. Authenticated requests check
expiry, revocation, and user activity; logout revokes only the current session.
Password reset and email verification are not implemented yet.

Ownership/deletion: `user_id` references `users.id ON DELETE CASCADE`. Revoking
a session sets `revoked_at`; sessions are never revived by clearing it.
Sessions have no `updated_at`; creation and one-way revocation are the relevant
lifecycle events.

### `resumes`

Purpose: minimal metadata about a user-provided resume, not the document itself.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; FK to `users.id` |
| `original_filename` | `TEXT` (`Text`) | NOT NULL; untrusted display metadata |
| `file_type` | `VARCHAR(8)` (`String(8)`) | NOT NULL; `pdf` or `docx` |
| `file_size_bytes` | `BIGINT` (`BigInteger`) | NOT NULL; positive and at most the current 5 MiB upload limit |
| `page_count` | `INTEGER` (`Integer`) | NULL when unavailable (for example DOCX); otherwise positive |
| `word_count` | `INTEGER` (`Integer`) | NOT NULL; zero or greater |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |

Constraints/indexes: unique `(user_id, id)` is required as the target of the
ownership-safe composite foreign key from `analyses`; CHECK file type, file
size, page count, and word count. Index `(user_id, created_at DESC)` for the
resume list. The composite unique index does not replace this history index.
Resume metadata is immutable after upload; a correction is represented by a new
upload rather than editing its source metadata.

Privacy and deletion: do not store uploaded bytes or extracted text in this
table. A filename may itself contain identifying information, so expose it
only to its owner and sanitize it for display. Deleting a resume cascades to
analyses based on it and all downstream recommendations, interview sessions,
answers, and reviews. This favors predictable erasure over retaining reports
that refer to deleted source metadata.

### `analyses`

Purpose: immutable, historical match result for a specific user's resume and a
target role.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; owner |
| `resume_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; parent resume |
| `target_job_title` | `VARCHAR(200)` (`String(200)`) | NULL when no title was supplied |
| `overall_score` | `DOUBLE PRECISION` (`Float`) | NULL when unavailable; otherwise 0–100 |
| `score_status` | `VARCHAR(32)` (`String(32)`) | NOT NULL; `complete`, `partial`, `insufficient_requirements`, or defensive `unavailable` |
| `required_skill_coverage` | `DOUBLE PRECISION` (`Float`) | NULL if there are no classified required skills; otherwise 0–100 |
| `preferred_skill_coverage` | `DOUBLE PRECISION` (`Float`) | NULL if there are no classified preferred skills; otherwise 0–100 |
| `semantic_similarity` | `DOUBLE PRECISION` (`Float`) | NULL when embedding comparison is unavailable; raw cosine range −1 to 1 |
| `semantic_component` | `DOUBLE PRECISION` (`Float`) | NULL when unavailable; normalized scoring component range 0–100 |
| `scoring_version` | `VARCHAR(32)` (`String(32)`) | NOT NULL; current backend reports `v1` |
| `snapshot_version` | `SMALLINT` (`SmallInteger`) | NOT NULL; default 1; positive |
| `skill_snapshot` | `JSONB` (`JSONB`) | NOT NULL; validated skill lists and structured skill-gap analysis |
| `score_details` | `JSONB` (`JSONB`) | NOT NULL; effective weights and weighted contributions |
| `analysis_metadata` | `JSONB` (`JSONB`) | NOT NULL; safe warnings, disclaimer, and embedding metadata |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |

Constraints/indexes: unique `(user_id, id)` for ownership-safe child references.
Composite FK `(user_id, resume_id)` references `resumes(user_id, id) ON DELETE
CASCADE`; this prevents an analysis from linking to another user's resume.
`user_id` references `users.id ON DELETE CASCADE`. CHECK all present coverage
and component scores are 0–100, overall score is 0–100, `score_status` is one
of the documented values, semantic similarity is −1–1, and snapshot version
is positive. Do not require optional metrics to be
present: the backend intentionally returns `null` if a metric cannot be
calculated. Index `(user_id, created_at DESC)` for history and
`(user_id, resume_id)` for composite-FK checks and resume deletion.
Analyses are immutable snapshots and have no `updated_at`; a new calculation
creates a new row.

The scalar score columns are authoritative for querying and sorting.
`score_details` contains only weights/contributions (not duplicate copies of
the scalar scores). `skill_snapshot` contains the backend's canonical skill
lists and `SkillGapAnalysis` data: matched/missing classifications, category
coverage, priorities, foundations, and suggested learning order. It does not
duplicate skill names into additional relational tables. `analysis_metadata`
contains non-secret information needed to re-render a past report, such as
embedding model/dimension/chunk counts, safe warnings, and the disclaimer.
Validate snapshot shapes with versioned Pydantic schemas when reading them.

Do not persist raw/cleaned resume text, the raw job description, vectors, or
prompts by default. The target title and validated analysis snapshot are
enough to display history and, after endpoint adaptation, to request new
recommendations or interview questions without retaining the source document.
Re-running the original match algorithm exactly would require the original
documents and model/runtime versions; offer opt-in encrypted document storage
only if that product requirement is approved.

### `recommendations`

Purpose: retain each validated generation attempt for an analysis. More than
one row per analysis supports regeneration and comparison over time.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; owner |
| `analysis_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; parent analysis |
| `generation_source` | `VARCHAR(24)` (`String(24)`) | NOT NULL; `ollama` or `rule_based_fallback` |
| `model_name` | `VARCHAR(100)` (`String(100)`) | NULL if not known/applicable; configured model name only, not a prompt |
| `content` | `JSONB` (`JSONB`) | NOT NULL; validated assessment, improvements, learning roadmap, and project ideas |
| `content_version` | `SMALLINT` (`SmallInteger`) | NOT NULL; default 1; positive |
| `generation_time_seconds` | `DOUBLE PRECISION` (`Float`) | NULL if unavailable; otherwise non-negative |
| `warnings` | `JSONB` (`JSONB`) | NOT NULL; default empty JSON array; safe user-facing warnings only |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |

Constraints/indexes: composite FK `(user_id, analysis_id)` references
`analyses(user_id, id) ON DELETE CASCADE`; this ensures the attempt belongs to
the analysis owner's account. CHECK source, positive content version, and
non-negative generation time. Index `(user_id, analysis_id, created_at DESC)`
for attempts by analysis and latest-attempt queries.

Store only validated final content, not raw Ollama output, system/user prompts,
exception text, internal validation details, or private model diagnostics. The
source field remains authoritative: `rule_based_fallback` must never be
presented as successful Ollama generation. Version the JSONB structure as its
fields evolve.
Attempts are immutable and have no `updated_at`; each regeneration inserts a
new recommendation row.

### `interview_sessions`

Purpose: resumable question-generation and practice configuration for an
analysis.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; owner |
| `analysis_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; parent analysis |
| `difficulty` | `VARCHAR(16)` (`String(16)`) | NOT NULL; `beginner`, `intermediate`, or `advanced` |
| `question_count` | `SMALLINT` (`SmallInteger`) | NOT NULL; requested count, 1–5 per current API |
| `generated_question_count` | `SMALLINT` (`SmallInteger`) | NOT NULL; actual returned count, 0–5 and no more than requested |
| `include_answers` | `BOOLEAN` (`Boolean`) | NOT NULL; default `true` |
| `generation_source` | `VARCHAR(24)` (`String(24)`) | NOT NULL; `ollama` or `rule_based_fallback` |
| `model_name` | `VARCHAR(100)` (`String(100)`) | NULL if unavailable; configured model name only |
| `practice_status` | `VARCHAR(16)` (`String(16)`) | NOT NULL; default `in_progress`; `in_progress`, `completed`, or `abandoned` |
| `generation_time_seconds` | `DOUBLE PRECISION` (`Float`) | NULL if unavailable; otherwise non-negative |
| `warnings` | `JSONB` (`JSONB`) | NOT NULL; default empty array; safe user-facing text only |
| `sample_answer_status` | `VARCHAR(16)` (`String(16)`) | NULL or `not_requested`, `not_started`, `passed`, or `partial`; safe answer-validation summary |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |
| `updated_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()`; update on practice/status changes |
| `completed_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NULL unless status is `completed` |

Constraints/indexes: composite FK `(user_id, analysis_id)` references
`analyses(user_id, id) ON DELETE CASCADE`; CHECK difficulty, source, status,
question count bounds, generated count not exceeding requested count, answer
status values, and completed timestamp consistency. Index
`(user_id, analysis_id, created_at DESC)` to load resumable sessions by
analysis.

The session's `updated_at` uses SQLAlchemy `onupdate=now()`; direct SQL updates
must set it explicitly. The session is resumable because it retains all generated question rows and
their per-question state. Mark it completed when every generated question has
been practiced; reopening a completed session may set it back to `in_progress`
and clear `completed_at`. Do not regenerate questions when resuming. The
question response's current integer IDs can be mapped to the persisted
question `position`; database UUIDs remain the stable internal identifiers.

### `interview_questions`

Purpose: store the validated, ordered question set generated for one session.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `interview_session_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; FK to session |
| `position` | `SMALLINT` (`SmallInteger`) | NOT NULL; 1–5, unique within session |
| `category` | `VARCHAR(24)` (`String(24)`) | NOT NULL; `technical`, `practical`, `skill_gap`, `scenario_based`, or `behavioral` |
| `skill_name` | `TEXT` (`Text`) | NULL for general questions |
| `skill_status` | `VARCHAR(24)` (`String(24)`) | NOT NULL; `matched`, `missing_required`, `missing_preferred`, `unclassified`, or `general` |
| `question_text` | `VARCHAR(300)` (`String(300)`) | NOT NULL; non-blank |
| `hint` | `VARCHAR(180)` (`String(180)`) | NULL if absent |
| `sample_answer` | `VARCHAR(700)` (`String(700)`) | NULL when excluded or rejected as unsafe/invalid |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |

Constraints/indexes: FK `interview_session_id` references
`interview_sessions.id ON DELETE CASCADE`; unique `(interview_session_id,
position)`; CHECK position range, category, classification, and non-blank
question text. That unique index also supports ordered question retrieval; no
second `(session, position)` index is needed. Application validation should
also ensure `position <= generated_question_count` for the parent session.

Questions are immutable after generation. Update them only through an
explicit user-requested new question set, which creates a new session rather
than overwriting the old one. Never persist internal prompts or diagnostics.
Question rows have no `updated_at`; their content and position remain fixed
for the life of the session.

### `interview_answers`

Purpose: store one editable written/practice state row per question, while
allowing speaking practice with no written answer.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `question_id` | `UUID` (`UUID(as_uuid=True)`) | PK and FK to `interview_questions.id` |
| `answer_text` | `TEXT` (`Text`) | NULL; optional user-written response |
| `is_practiced` | `BOOLEAN` (`Boolean`) | NOT NULL; default `false` |
| `hint_viewed` | `BOOLEAN` (`Boolean`) | NOT NULL; default `false` |
| `sample_answer_viewed` | `BOOLEAN` (`Boolean`) | NOT NULL; default `false` |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |
| `updated_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()`; update when answer/state changes |

`updated_at` uses SQLAlchemy `onupdate=now()`; direct SQL edits must set it
explicitly. Constraints/indexes: `question_id` is both PK and FK to
`interview_questions.id ON DELETE CASCADE`; this enforces at most one editable
answer record per question. The foreign key itself supports lookup and no
duplicate index is required. Create a row when an answer or practice/view
state first changes; leave `answer_text` NULL for speaking-only practice.
Validate a reasonable answer-size limit at the API layer to limit abuse, not
by an arbitrary database limit that could truncate legitimate practice.

Ownership is inherited through question → session → analysis → user. Every
answer read/write must authorize the owning user through those joins.

### `skill_reviews`

Purpose: preserve the user's reviewed/unreviewed checklist without changing
the original match score.

| Column | PostgreSQL type (SQLAlchemy) | Null/default and rules |
| --- | --- | --- |
| `id` | `UUID` (`UUID(as_uuid=True)`) | PK; `gen_random_uuid()` |
| `user_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; owner |
| `analysis_id` | `UUID` (`UUID(as_uuid=True)`) | NOT NULL; parent analysis |
| `skill_key` | `TEXT` (`Text`) | NOT NULL; canonical case-folded skill key |
| `skill_name` | `TEXT` (`Text`) | NOT NULL; canonical display name from the snapshot |
| `reviewed_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NULL means not reviewed; set to `now()` when checked |
| `created_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()` |
| `updated_at` | `TIMESTAMPTZ` (`DateTime(timezone=True)`) | NOT NULL; `now()`; update when review toggles |

Constraints/indexes: composite FK `(user_id, analysis_id)` references
`analyses(user_id, id) ON DELETE CASCADE`; unique `(analysis_id, skill_key)`;
CHECK key/name are non-blank and key is normalized. The unique index supports
analysis/skill lookup. Add `(user_id, analysis_id)` to support the composite
foreign key and efficient account-scoped cascade operations.

The frontend currently creates a review ID from requirement category and
normalized skill, but it de-duplicates skills across groups. The persistent
identity should be `(analysis_id, skill_key)` so a skill has one review state
per report. Unchecking sets `reviewed_at` back to NULL. Review state never
updates score columns or scoring snapshots. `updated_at` uses SQLAlchemy
`onupdate=now()`; direct SQL updates must set it explicitly.

## Entity relationship diagram

```mermaid
erDiagram
    USERS ||--o{ USER_SESSIONS : owns
    USERS ||--o{ RESUMES : owns
    USERS ||--o{ ANALYSES : owns
    RESUMES ||--o{ ANALYSES : analyzed_for
    ANALYSES ||--o{ RECOMMENDATIONS : produces
    ANALYSES ||--o{ INTERVIEW_SESSIONS : prepares
    INTERVIEW_SESSIONS ||--|{ INTERVIEW_QUESTIONS : contains
    INTERVIEW_QUESTIONS ||--o| INTERVIEW_ANSWERS : may_have
    ANALYSES ||--o{ SKILL_REVIEWS : tracks

    USERS {
        uuid id PK
        varchar email_normalized UK
        varchar password_hash
        boolean is_active
    }
    USER_SESSIONS {
        uuid id PK
        uuid user_id FK
        bytea token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
    }
    RESUMES {
        uuid id PK
        uuid user_id FK
        varchar original_filename
        varchar file_type
        bigint file_size_bytes
    }
    ANALYSES {
        uuid id PK
        uuid user_id FK
        uuid resume_id FK
        float overall_score
        varchar score_status
        jsonb skill_snapshot
    }
    RECOMMENDATIONS {
        uuid id PK
        uuid user_id FK
        uuid analysis_id FK
        varchar generation_source
        jsonb content
    }
    INTERVIEW_SESSIONS {
        uuid id PK
        uuid user_id FK
        uuid analysis_id FK
        varchar difficulty
        varchar practice_status
    }
    INTERVIEW_QUESTIONS {
        uuid id PK
        uuid interview_session_id FK
        smallint position
        varchar category
        text question_text
    }
    INTERVIEW_ANSWERS {
        uuid question_id PK, FK
        text answer_text
        boolean is_practiced
    }
    SKILL_REVIEWS {
        uuid id PK
        uuid user_id FK
        uuid analysis_id FK
        varchar skill_key
        timestamptz reviewed_at
    }
```

Read each arrow from parent to child: one user can own many resumes; one resume
can have many analyses; and each analysis can have many recommendation attempts,
interview sessions, and skill reviews. Each interview session has ordered
questions, while each question may have zero or one answer/progress row. The
composite owner foreign keys on analyses and analysis children prevent
cross-account links even if an application bug supplies mismatched IDs.

## JSONB, constraints, and indexes

JSONB is for validated historical snapshots, not a shortcut for storing whole
API payloads. `skill_snapshot` has `snapshot_version`; recommendation `content`
has `content_version`. Parse both through a matching Pydantic version when
reading; add an explicit data migration before changing a persisted shape.
SQLAlchemy's plain JSONB type does not automatically detect every nested
in-place mutation. Treat historical snapshots as immutable and replace the
whole root value when intentionally updating one, or use `flag_modified` for a
controlled update; do not silently mutate nested values.
Relational columns remain authoritative for ownership, timestamps, score
filtering, source labels, and status. `score_details` is authoritative for
weights and point contributions; `skill_snapshot` is authoritative for skill
lists and gap detail. Do not store raw resumes, job descriptions, prompts,
tokens, or vectors in these snapshots. Add GIN indexes only if a measured query
needs JSONB containment; none are justified for the current UI.

All score constraints preserve backend scales: coverage and normalized score
components are nullable 0–100 values; raw semantic similarity is nullable −1
to 1; overall score is nullable 0–100. Required/preferred coverage may be
NULL when the job description has none in that category. A missing embedding
must not be converted to zero. The backend currently uses `complete`,
`partial`, or `insufficient_requirements` for public match results; the
defensive `unavailable` value accommodates the lower-level scoring helper.

Primary-key and unique-constraint indexes are already sufficient for direct
ID, email, token digest, per-session question position, per-analysis review,
and per-question answer lookup. Additional composite indexes are limited to
common access paths: user's recent history, session expiry cleanup, resume
relationship cleanup, latest recommendation attempts, and latest sessions.
Do not add full-text, vector, partitioning, or caching infrastructure before
measurements show a need.

## Privacy, authorization, and retention

- Do not persist or expose user-specific records until authentication and
  ownership checks are added to every route that accesses them.
- Every query for a resume, analysis, recommendation, interview session,
  question, answer, or skill review must scope through the authenticated
  `user_id`. Child IDs are not authorization tokens. Apply checks before
  returning or mutating data; the composite foreign keys are a second line of
  defense, not a replacement for authorization.
- Account deletion cascades to session hashes, resumes, analyses, generated
  content, interview answers/progress, and skill-review state. Resume deletion
  cascades to its analyses and descendants. Analysis deletion cascades to its
  recommendation attempts, interview sessions/questions/answers, and skill
  reviews. Delete related database rows in one transaction. The analysis
  deletion API intentionally retains Resume metadata, including orphaned
  metadata; deleting a Resume here could also erase other analyses that share
  it. A future orphan-cleanup policy would need a separate concurrency-safe
  operation.
- Do not retain original PDF/DOCX files or raw extracted resume text by
  default. If regeneration from the original documents becomes a requirement,
  ask for explicit opt-in, store files in private encrypted object storage
  outside PostgreSQL, enforce a retention period, and provide deletion controls.
- Resume metadata, target job title, scores, answers, recommendations, and
  career plans may still be personal data. Explain retention and deletion
  before saving; allow users to delete analyses and generated content. Define
  separate retention controls for written practice answers.
- Keep logs free of resume text, job descriptions, passwords, session tokens,
  raw AI prompts/responses, answer text, and database URLs. Log opaque record
  IDs only where access controls make that appropriate; sanitize exception
  details.
- Backups are sensitive copies. Encrypt them, restrict operator access, set
  retention/expiry, and document when account deletion propagates to backup
  media. Test restore procedures without exposing production data.
- The current development database role owns the application schema and is
  used by the existing Alembic setup. For production, separate a controlled
  migration/owner role from a runtime role limited to the required DML and
  schema `USAGE` privileges. Store both credentials in a secret manager; do not
  grant extra privileges as part of this design step.
- Argon2id password hashing, login/registration rate limits, cookie sessions,
  CSRF checks, and owner-scoped optional analysis persistence are implemented.
  Email verification, password recovery, account deletion, history APIs, and
  recommendation/interview persistence remain future work.

## Migration and implementation plan

1. Authentication and backend workspace authorization use password hashing,
   session cookies, expiry/revocation, and a shared current-user dependency.
   Resume/analysis repositories and optional match persistence are implemented;
   saved recommendation workflows and an account deletion policy remain future
   work.
2. The nine SQLAlchemy models are registered through `app/models/__init__.py`
   on the existing `Base`. Keep metadata schema-neutral to match the current
   Alembic `search_path` strategy. Add JSONB Pydantic validators and persistence
   services before storing API data.
3. Create a first Alembic revision only after model review. Order tables by
   dependency: `users`; `user_sessions` and `resumes`; `analyses` (including
   composite ownership constraints); then recommendations, interview sessions,
   questions, answers, and skill reviews. PostgreSQL can add some foreign keys
   after table creation if the migration order requires it.
4. Review autogenerated SQL for schema qualification, `career_lens` version
   table location, check constraints, composite FK targets, cascade behavior,
   and indexes. Alembic autogeneration is a draft and may not infer every
   constraint or data migration correctly.
5. Apply the revision first to a disposable PostgreSQL database. Verify schema,
   constraints, indexes, and ownership mismatch rejection. Test downgrade on
   disposable data only; a downgrade can discard user data.
6. Add integration tests for CRUD, authorization, cross-user denial, cascade
   deletion, JSONB version decoding, and session expiry. Keep normal unit tests
   independent of a live PostgreSQL service.
7. Adapt recommendations and interview routes to use an authorized saved
   `analysis_id`, eliminating routine re-upload/reprocessing for regeneration.
   Persist a new recommendation attempt or interview session only after
   validated generation. Resume document retention remains opt-in.

The main migration risk is schema qualification. `career_lens` must already
exist and be usable by the migration role; Alembic must not create it. Online
connections set a schema-only search path and validate database, role, and
schema. Autogeneration reflects only the default schema under that search
path, while `alembic_version` is explicitly stored in `career_lens`. The current
models keep `Table.schema` unset unless the Alembic strategy is changed and
tested together with `schema_translate_map`. The validation `SELECT` uses
SQLAlchemy's autobegin behavior, so the successful read-only preflight
transaction is committed before Alembic starts its own transaction. Alembic
then commits a successful migration or rolls back a failed migration before
the connection and disposable engine are closed.

## Known limitations and open design questions

1. Choose the authentication/session mechanism, email verification and account
   recovery policy before implementing `users` and `user_sessions`.
2. Decide whether analysis history is opt-in or saved automatically, and set
   retention periods for metadata, JSON snapshots, recommendations, and
   interview answers.
3. Confirm whether resume filenames are needed after upload; omitting or
   replacing them with a safe display name reduces PII exposure.
4. Decide whether any product feature truly needs original resume files or
   job-description text after analysis. Current recommendation/interview API
   contracts require re-upload, but stored match snapshots can support a
   safer future analysis-ID contract.
5. Decide how long encrypted backups retain deleted data and how to communicate
   that deletion window.
6. Confirm whether analysis warning text and embedding model metadata should
   be shown in history, or whether a smaller `analysis_metadata` snapshot is
   preferable.
7. Confirm future runtime and migration role names/credentials before
   production deployment. The existing development role configuration is not
   a production privilege design.

## Recommended implementation order

Authentication and ownership checks → persistence services → reviewed first
migration → disposable-database migration/integration tests →
analysis persistence → recommendation/interview persistence by analysis ID →
retention and deletion controls.
