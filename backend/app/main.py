from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from app.api.embeddings import router as embeddings_router
from app.api.interviews import router as interviews_router
from app.api.jobs import router as jobs_router
from app.api.matches import router as matches_router
from app.api.recommendations import router as recommendations_router
from app.api.resumes import router as resumes_router

app = FastAPI(
    title="CareerLens AI",
    description="AI-powered Resume Analyzer and Job Matcher",
    version="0.1.0"
)

app.include_router(resumes_router)
app.include_router(embeddings_router)
app.include_router(interviews_router)
app.include_router(jobs_router)
app.include_router(matches_router)
app.include_router(recommendations_router)


@app.exception_handler(RequestValidationError)
async def sanitize_job_validation_errors(
    request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    """Avoid echoing submitted job text in job-request validation errors."""
    if request.url.path in {"/api/v1/jobs/analyze", "/api/v1/matches/analyze", "/api/v1/recommendations/analyze", "/api/v1/interviews/generate"}:
        safe_errors = [
            {
                "loc": item.get("loc", ()),
                "msg": item.get("msg", "Invalid request value."),
                "type": item.get("type", "value_error"),
            }
            for item in error.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": safe_errors})
    return await request_validation_exception_handler(request, error)


@app.get("/")
def home():
    return {
        "message": "Welcome to CareerLens AI",
        "version": "0.1.0"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


