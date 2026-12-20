<p align="center">
  <img src="docs/visuals/cover.png" width="100%" alt="CareerLens AI — See where your resume fits the role.">
</p>

<p align="center">
  <a href="https://frontend-zeta-mocha-12.vercel.app"><strong>Open CareerLens ↗</strong></a> &nbsp; · &nbsp;
  <a href="docs/demo/sample-cv.docx?raw=true"><strong>Download sample CV</strong></a> &nbsp; · &nbsp;
  <a href="#engineering">Engineering</a> &nbsp; · &nbsp;
  <a href="#evaluation">Evaluation</a> &nbsp; · &nbsp;
  <a href="#development">Development</a>
</p>

**CareerLens AI** compares a PDF or DOCX resume with a job posting. It shows which requirements the resume covers, where the evidence is thin and what to practice before an interview.

## Would you apply for this job?

> We are looking for a backend developer with Python and FastAPI. Proficiency in SQL is expected. AWS would be helpful.

<img src="docs/visuals/report.png" alt="Sample report. The CV covers all three required skills, Python, FastAPI and SQL. AWS is preferred and absent from the CV." width="100%">

The words **“would be helpful”** matter. They make AWS a preference. The candidate can focus on explaining how they built APIs and handled database transactions. If they have AWS experience, they can add a concrete example.

<details>
<summary><strong>Try this example with a fictional resume</strong></summary>

1. [Download the sample CV](docs/demo/sample-cv.docx?raw=true) and [open CareerLens](https://frontend-zeta-mocha-12.vercel.app). Register or sign in. The free backend may take a minute to wake up.
2. Start a new analysis, upload the CV and paste the paragraph above. No special headings are necessary. Leave external AI off for this example.
3. Check the skill breakdown against the illustration. Export a PDF, or open interview practice to explore the role.

</details>

## From a posting to an interview

| What you want to do | How CareerLens helps |
| :--- | :--- |
| **Find a role** | Compare resume skills with listings from Canonical, Grafana Labs and GitLab through Greenhouse. Availability varies by employer. |
| **Review the match** | Inspect matched skills, gaps and the contribution of each scoring factor. When priorities are unclear, check skill overlap. |
| **Prepare for the interview** | Generate career suggestions and practice role-specific questions. Review sample answers after trying your own. |
| **Keep the result** | Export a PDF or opt into a saved report. Remove saved analyses from your history at any time. |

## Engineering

<img src="docs/visuals/weights.png" width="100%" alt="Default weights for the match score. Required skills 60%, preferred skills 15%, semantic similarity 25%.">

The API calculates coverage from recognized skills. MiniLM compares the meaning of the two documents. If a signal is unavailable, the engine redistributes its weight across available signals. If neither skill group can be classified, it withholds the overall score. **The result estimates alignment, not the chance of getting hired.**

[Read the matching engine](backend/app/services/matching_engine.py) · [Inspect the formula](backend/app/services/scoring_service.py) · [Review classification](backend/app/services/natural_requirements.py)

<details>
<summary><strong>System architecture and deployment</strong></summary>

```mermaid
flowchart TD
    UI["React + TypeScript · Vercel"] -->|"Same-origin API proxy"| API["FastAPI · Docker on Render"]
    API --> Skills["Skill extraction and classification"]
    API --> Model["MiniLM · ONNX Runtime"]
    Skills --> Score["Weighted match score"]
    Model --> Score
    Score --> Report["Analysis report"]
    Report -->|"Optional save"| DB[("Neon PostgreSQL")]
    API -.->|"With permission"| AI["Groq"]
```

The backend runs a single worker. Rate limits are local to that process. Scaling to more workers requires shared rate limits and a review of memory and database connections.

[Docker](docs/docker-deployment.md) · [Vercel routing](docs/vercel-frontend-deployment.md) · [Cloud deployment](docs/cloud-deployment-readiness.md) · [Production checklist](docs/production-readiness.md)

</details>

<details>
<summary><strong>Privacy, authentication and AI consent</strong></summary>

Saved history includes report data and file metadata. It excludes the uploaded document, extracted resume text and original job description. Session cookies, signed CSRF tokens and ownership checks protect account actions.

For ambiguous requirements, users can allow the classifier to send short job excerpts and skill names to Groq. That classification request excludes the resume. If Groq is unavailable, the local findings remain available.

[Authentication](docs/authentication-design.md) · [History](docs/analysis-history-design.md) · [Database](docs/database-design.md) · [Rate limits](docs/rate-limiting.md) · [Security review](docs/security-review.md) · [AI providers](docs/ai-provider-configuration.md)

</details>

## Evaluation

**Could the model run in less memory without changing the ranking?** I compared two MiniLM runtimes on the same synthetic inputs before choosing ONNX for deployment.

| Local comparison | Sentence Transformers | ONNX Runtime |
| :--- | ---: | ---: |
| Peak process memory | 538 MB | 235 MB |
| Correct full rankings | 18 / 20 | 18 / 20 |

ONNX used **about 56% less peak memory** in this run. Both runtimes missed two complete orderings. These measurements describe the benchmark process on one machine. Hosting memory and response times can differ.

A separate [31-case benchmark](backend/benchmark-results/accuracy-report.json) measured 1.00 F1 for extraction and both classification categories on synthetic examples. It does not establish accuracy on arbitrary postings or evaluate live Groq responses.

[Evaluation methodology](docs/accuracy-evaluation.md) · [Provider comparison script](backend/compare_embedding_providers.py)

## Development

Start with the [frontend guide](frontend/README.md), [authentication setup](docs/authentication-design.md), [database testing guide](docs/database-testing.md) and [Docker instructions](docs/docker-deployment.md). Use a local database and fresh secrets. Keep real environment files out of Git.

With dependencies and the backend virtual environment configured, run these checks from the repository root in PowerShell.

```powershell
Set-Location backend
.\.venv\Scripts\python.exe -m pytest -q --tb=short
.\.venv\Scripts\python.exe accuracy_benchmark.py
Set-Location ..\frontend
npm run build
npm run lint
```

---

<p align="center">Built by <a href="https://github.com/ishann-create"><strong>Ishan</strong></a> &nbsp; · &nbsp; <a href="https://frontend-zeta-mocha-12.vercel.app">Try CareerLens ↗</a></p>
