# CareerLens AI

An AI-powered Resume Analyzer and Job Matching Platform.

## Project Overview

CareerLens AI helps job seekers analyze their resumes
against job descriptions, identify skill gaps and receive
personalized career improvement recommendations.

## Planned Features

- Resume upload (PDF and DOCX)
- Resume text extraction
- Job description analysis
- Skill extraction
- Semantic similarity matching
- Resume-job match scoring
- Missing skill identification
- AI-powered resume suggestions
- Personalized interview questions
- Skill development roadmap
- Downloadable analysis reports
- User authentication
- Analysis history

## Technology Stack

### Frontend
- React.js
- TypeScript
- Tailwind CSS

### Backend
- Python
- FastAPI
- Pydantic
- SQLAlchemy

### Artificial Intelligence
- Hugging Face
- Sentence Transformers
- Ollama
- Qwen2.5
- Scikit-learn

Provider settings, Groq consent behavior and the synthetic demo are documented
in [AI provider configuration](docs/ai-provider-configuration.md).

### Database
- PostgreSQL

See [the database design](docs/database-design.md) for the proposed relational
schema, data-retention approach, ownership rules, and future migration plan.
The repository contains the registered SQLAlchemy models and the initial
Alembic revision (`cb4b029e4cdd`); whether that revision is applied depends on
the target database and is not inferred from the migration file.
See the [persistent analysis history architecture](docs/analysis-history-design.md)
for the current-state audit, opt-in save workflow, API contracts, ownership
rules, and incremental implementation roadmap.
See the [synthetic accuracy evaluation](docs/accuracy-evaluation.md) for the
manually labeled benchmark and its limitations, the [defensive security
review](docs/security-review.md) for source-level controls and deployment risks,
and the [production readiness checklist](docs/production-readiness.md) for
configuration and release gates.
The cloud-specific deployment review is in
[cloud deployment readiness](docs/cloud-deployment-readiness.md).
For the production container build, runtime configuration, health probes and
separate migration procedure, see the [Docker deployment guide](docs/docker-deployment.md).
For Vercel frontend routing and same-origin API proxy configuration, see the
[Vercel frontend deployment guide](docs/vercel-frontend-deployment.md).

## Authentication and CSRF

The backend includes registration, login, current-user, logout, and signed
CSRF-token endpoints. Configure the required CSRF signing key and trusted
origins from `backend/.env.example`; never use the placeholder key. See
[the authentication security guide](docs/authentication-design.md) for safe
PowerShell key generation, local host guidance, Swagger steps, and remaining
production requirements. Local process-based rate limits are configured in
the same example file; see [the rate limiting guide](docs/rate-limiting.md).
They are not shared across workers and do not provide distributed production
protection. Cookie authentication is not production-ready until HTTPS, account
verification, and a reviewed deployment-specific CSRF/CORS policy are in place.

### Development and Deployment
- Git and GitHub
- Docker
- Linux

## Project Structure

- backend/ - Backend APIs and AI processing
- frontend/ - User interface (planned)
- docs/ - Project documentation
- notebooks/ - AI experiments
- sample_data/ - Synthetic testing data

## Development Roadmap

- [ ] Phase 1 - Project setup
- [ ] Phase 2 - Backend development
- [ ] Phase 3 - Resume parsing
- [ ] Phase 4 - AI integration
- [ ] Phase 5 - Matching algorithm
- [ ] Phase 6 - Frontend development
- [ ] Phase 7 - Database integration
- [ ] Phase 8 - Authentication
- [ ] Phase 9 - Testing
- [ ] Phase 10 - Cloud deployment

## Project Status

Under Development.

## Author

Ishan
