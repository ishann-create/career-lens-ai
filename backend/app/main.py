import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from app.api.auth import router as auth_router
from app.api.embeddings import router as embeddings_router
from app.api.database import router as database_router
from app.api.interviews import router as interviews_router
from app.api.jobs import router as jobs_router
from app.api.matches import router as matches_router
from app.api.recommendations import router as recommendations_router
from app.api.resumes import router as resumes_router
from app.db.session import dispose_engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Release database pool resources when the application shuts down."""
    yield
    dispose_engine()

app = FastAPI(
    title="CareerLens AI",
    description="AI-powered Resume Analyzer and Job Matcher",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def prevent_auth_response_caching(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Prevent browsers and shared caches from storing auth responses."""
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/auth/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def get_cors_allowed_origins() -> list[str]:
    """Return explicit browser origins configured for the frontend."""
    configured_origins = os.getenv("CORS_ALLOWED_ORIGINS", "")
    if not configured_origins.strip():
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    origins = [origin.strip().rstrip("/") for origin in configured_origins.split(",") if origin.strip()]
    if any("*" in origin for origin in origins):
        raise ValueError("CORS_ALLOWED_ORIGINS must contain explicit origins; wildcards are not allowed.")
    return origins


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Accept", "Content-Type", "Authorization"],
)

app.include_router(resumes_router)
app.include_router(database_router)
app.include_router(embeddings_router)
app.include_router(interviews_router)
app.include_router(jobs_router)
app.include_router(matches_router)
app.include_router(recommendations_router)
app.include_router(auth_router)


@app.exception_handler(RequestValidationError)
async def sanitize_job_validation_errors(
    request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    """Sanitize request errors that could echo sensitive submitted data."""
    if request.url.path in {"/api/v1/auth/register", "/api/v1/auth/login"}:
        public_fields = {"full_name", "email", "password"}
        safe_errors = []
        for item in error.errors():
            location = item.get("loc", ())
            safe_location = ["body"]
            if (
                len(location) > 1
                and location[0] == "body"
                and isinstance(location[1], str)
                and location[1] in public_fields
            ):
                safe_location.append(location[1])
            safe_errors.append(
                {
                    "loc": safe_location,
                    "msg": "Invalid authentication field.",
                    "type": item.get("type", "value_error"),
                }
            )
        return JSONResponse(status_code=422, content={"detail": safe_errors})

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


