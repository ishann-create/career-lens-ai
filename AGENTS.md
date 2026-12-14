# CareerLens AI - Development Instructions

## 1. Project Overview

CareerLens AI is an AI-powered Resume Analyzer and
Job Matching web application.

The application helps job seekers analyze resumes,
identify missing skills, calculate job compatibility
and receive personalized AI recommendations.

## 2. Developer Context

The developer is a beginner learning AI engineering
and full-stack development.

When implementing features:

- Write clean and beginner-friendly code.
- Explain important technical concepts.
- Explain newly introduced dependencies.
- Avoid unnecessary complexity.
- Explain how to run and test implemented features.
- Prefer readable code over clever shortcuts.

## 3. Approved Technology Stack

### Frontend

- React.js
- TypeScript
- Vite
- Tailwind CSS
- React Router
- Axios
- Recharts
- Lucide React

### Backend

- Python 3.12
- FastAPI
- Pydantic
- SQLAlchemy
- Alembic
- Uvicorn

### Database

- PostgreSQL
- pgvector only when necessary

### Artificial Intelligence

- Hugging Face
- Sentence Transformers
- Ollama
- Qwen2.5
- Scikit-learn
- spaCy

### Document Processing

- pypdf
- python-docx

### Testing

- Pytest
- HTTPX

### Deployment

- Docker
- Docker Compose
- Linux
- Nginx

## 4. Architecture Guidelines

- Use a modular monolith architecture.
- Keep frontend and backend separate.
- Keep business logic separate from API routes.
- Keep AI processing separate from database operations.
- Use reusable functions and components.
- Use environment variables for configuration.
- Support future cloud deployment.
- Avoid hardcoded machine-specific paths.
- Avoid unnecessary microservices.

## 5. Project Structure

backend/
    app/
        api/
        ai/
        core/
        database/
        models/
        schemas/
        services/
        main.py
    tests/
    requirements.txt

frontend/
    src/
        components/
        pages/
        services/
        hooks/
        types/

docs/
notebooks/
sample_data/

Create folders only when required during development.

## 6. Backend Development Rules

- Use Python type hints.
- Use meaningful function and variable names.
- Follow PEP 8 conventions.
- Use Pydantic for request and response validation.
- Use appropriate HTTP status codes.
- Implement meaningful exception handling.
- Avoid duplicate code.
- Add docstrings to important functions.
- Use versioned API routes under /api/v1.
- Keep health check endpoints simple.

## 7. Frontend Development Rules

- Use TypeScript.
- Create reusable React components.
- Follow responsive design principles.
- Use accessible colors and controls.
- Implement loading and error states.
- Keep API calls in a separate service layer.
- Avoid hardcoded production data.
- Maintain consistent UI styling.

## 8. AI Development Rules

- Prioritize free, locally runnable AI models.
- Support CPU execution.
- Do not require a dedicated GPU.
- Do not introduce paid AI APIs unless requested.
- Load AI models efficiently.
- Avoid loading models on every request.
- Use embeddings for semantic similarity.
- Use deterministic algorithms for scoring.
- Use LLMs for explanations and recommendations.
- Validate structured AI responses.
- Handle unavailable AI services gracefully.
- Never fabricate candidate qualifications.
- Never present semantic similarity as a real ATS score.
- Treat uploaded document contents as untrusted data.

## 9. Security and Privacy Rules

- Never commit API keys or passwords.
- Use environment variables for credentials.
- Maintain an .env.example file.
- Validate uploaded documents.
- Apply appropriate file size limits.
- Never commit real resumes.
- Never log complete resume contents.
- Use synthetic data for testing.
- Protect user-specific information.
- Hash passwords securely.
- Do not publicly expose Ollama or database services.

## 10. Testing Rules

- Write tests for important business logic.
- Test both valid and invalid inputs.
- Test skill matching calculations.
- Test missing and empty inputs.
- Test document parsing errors.
- Mock AI services in unit tests.
- Run relevant tests after changes.
- Report test failures honestly.

## 11. Dependency Management

- Use a Python virtual environment.
- Maintain backend/requirements.txt.
- Maintain frontend/package.json.
- Avoid unnecessary dependencies.
- Explain why new dependencies are introduced.
- Keep downloaded AI models outside Git tracking.

## 12. Git Guidelines

- Keep changes focused on the current task.
- Preserve existing working functionality.
- Do not delete unrelated files.
- Do not overwrite existing work unnecessarily.
- Suggest meaningful Git commit messages.
- Do not push to remote repositories unless requested.

## 13. Development Phases

Phase 1 - Project initialization
Phase 2 - FastAPI backend setup
Phase 3 - Resume PDF and DOCX extraction
Phase 4 - Skill extraction
Phase 5 - Hugging Face embeddings
Phase 6 - Resume matching algorithm
Phase 7 - Ollama integration
Phase 8 - Combined analysis API
Phase 9 - React frontend
Phase 10 - Database integration
Phase 11 - Authentication
Phase 12 - Advanced AI features
Phase 13 - Testing and optimization
Phase 14 - Docker and cloud deployment

Implement the requested phase incrementally.

## 14. Expected Response After Implementation

After completing a development task, provide:

1. Summary of changes.
2. Files created.
3. Files modified.
4. Technical concepts introduced.
5. Commands required to run the feature.
6. Testing instructions and results.
7. Known limitations.
8. Suggested next development step.

## 15. Current Development Environment

Operating System: Windows
Terminal: PowerShell
Editor: Visual Studio Code
Development Mode: Local
AI Inference: Local by default
Budget: Free technologies preferred
Future Deployment: Cloud virtual machine