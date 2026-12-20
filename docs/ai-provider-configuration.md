# AI provider configuration

CareerLens uses the same validated recommendation and interview pipelines with
three configured generation modes. Matching, skill extraction, and scoring
remain Python-owned and unchanged.

| `AI_PROVIDER` | Behavior |
| --- | --- |
| `ollama` (default) | Uses the existing local Ollama service. |
| `groq` | Sends a minimized allowlisted payload to Groq only when the user checks the consent control for that generation. Without consent the deterministic backend fallback is returned. |
| `rule_based` | Does not call an AI provider and returns deterministic guidance/questions. |

Set provider variables in the backend environment (never in the frontend):

```dotenv
AI_PROVIDER=groq
GROQ_API_KEY=provided-through-a-secret-manager
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1
GROQ_TIMEOUT_SECONDS=90
GROQ_MAX_COMPLETION_TOKENS=2048
GROQ_REASONING_EFFORT=medium
GROQ_MAX_RETRIES=1
```

The application defaults to `AI_PROVIDER=ollama` when the setting is absent.
Groq uses HTTPS, JSON-object output, Pydantic validation, a bounded retry, and
the configured completion and timeout limits. A 429 retry is attempted only
when Groq provides `Retry-After` and that delay fits inside the request time
budget. Internal reasoning is not requested or read.

## Data shared after affirmative consent

Recommendation calls can include the calculated score, score status, canonical
matched/missing skills, and skill-gap learning priorities/foundations. Interview
calls include selected canonical topics, requirement status, focus/category,
difficulty, whether an optional generic sample answer is requested, and a broad
role category. Raw resume files/text, names, email/phone/address, job
description, free-form title, user IDs, auth values, embeddings, and practice
answers are excluded. Generated text is validated before display or persistence.

Declining consent does not block the feature: the backend returns deterministic
guidance or questions with `source=rule_based_fallback`. Failed generation does
not silently switch providers. Existing successful saved recommendation
versions remain available if a later attempt falls back.

API responses and saved records identify `ollama`, `groq`, or
`rule_based_fallback`. The health endpoint only reports selected provider
configuration; it never makes a billable Groq model call. Persisting Groq source
requires applying the new Alembic revision through the usual reviewed migration
workflow. This implementation does not apply it automatically.

## Synthetic demo

From `backend`, preview the mode without making an external request:

```powershell
python groq_demo.py
```

After configuring Groq and reviewing the external data disclosure, explicitly
make two synthetic-only generation calls:

```powershell
python groq_demo.py --live
```

The demo does not read resumes or use the database. It prints source, model,
duration, validation, token counts when available, and a sanitized fallback
reason only.
