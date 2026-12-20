import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dotenv import dotenv_values

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from app.api.auth import router as auth_router
from app.api.analyses import router as analyses_router
from app.api.embeddings import router as embeddings_router
from app.api.database import router as database_router
from app.api.interviews import router as interviews_router
from app.api.persistent_guidance import router as persistent_guidance_router
from app.api.jobs import router as jobs_router
from app.api.matches import router as matches_router
from app.api.recommendations import router as recommendations_router
from app.api.resumes import router as resumes_router
from app.core.config import BACKEND_ENV_FILE
from app.core.production_config import validate_production_configuration
from app.db.session import dispose_engine, get_engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Release database pool resources when the application shuts down."""
    if _PRODUCTION:
        validate_production_configuration()
    yield
    dispose_engine()

_APP_ENV = (
    os.getenv("APP_ENV")
    or dotenv_values(BACKEND_ENV_FILE).get("APP_ENV")
    or "development"
).strip().lower()
_PRODUCTION = _APP_ENV == "production"

app = FastAPI(
    title="CareerLens AI",
    description="AI-powered Resume Analyzer and Job Matcher",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None if _PRODUCTION else "/docs",
    redoc_url=None if _PRODUCTION else "/redoc",
    openapi_url=None if _PRODUCTION else "/openapi.json",
)


@app.middleware("http")
async def prevent_auth_response_caching(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
) -> Response:
    """Prevent browsers and shared caches from storing auth responses."""
    response = await call_next(request)
    private_prefixes = (
        "/api/v1/auth/",
        "/api/v1/analyses",
        "/api/v1/resumes/",
        "/api/v1/matches/",
        "/api/v1/jobs/",
        "/api/v1/embeddings/",
        "/api/v1/interviews/",
        "/api/v1/recommendations/",
        "/api/v1/database/",
    )
    if request.url.path.startswith(private_prefixes):
        response.headers["Cache-Control"] = "no-store"
    return response


def get_cors_allowed_origins() -> list[str]:
    """Return explicit browser origins configured for the frontend."""
    configured_origins = get_local_setting("CORS_ALLOWED_ORIGINS", "")
    if not configured_origins.strip():
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    origins = [origin.strip().rstrip("/") for origin in configured_origins.split(",") if origin.strip()]
    if any("*" in origin for origin in origins):
        raise ValueError("CORS_ALLOWED_ORIGINS must contain explicit origins; wildcards are not allowed.")
    return origins


def get_local_setting(name: str, default: str) -> str:
    """Read one non-secret setting from process environment or backend dotenv."""
    configured = os.getenv(name)
    if configured is None:
        configured = dotenv_values(BACKEND_ENV_FILE).get(name)
    return configured if configured is not None else default


def get_cors_allowed_headers() -> list[str]:
    """Allow the configured CSRF header without allowing wildcard headers."""
    csrf_header = get_local_setting("CSRF_HEADER_NAME", "X-CSRF-Token").strip()
    return [
        "Accept",
        "Content-Type",
        "Authorization",
        csrf_header or "X-CSRF-Token",
    ]


app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=get_cors_allowed_headers(),
    expose_headers=["Retry-After"],
)

app.include_router(resumes_router)
app.include_router(database_router)
app.include_router(embeddings_router)
app.include_router(interviews_router)
app.include_router(jobs_router)
app.include_router(matches_router)
# Keep the static /recommendations/health route ahead of the saved
# recommendation /{recommendation_id} route registered below.
app.include_router(recommendations_router)
app.include_router(persistent_guidance_router)
app.include_router(analyses_router)
app.include_router(auth_router)


def custom_openapi_schema() -> dict:
    """Keep Swagger's CSRF header name aligned with backend configuration."""
    if app.openapi_schema is not None:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    csrf_header_name = get_local_setting(
        "CSRF_HEADER_NAME",
        "X-CSRF-Token",
    ).strip()
    if csrf_header_name:
        for path_item in schema.get("paths", {}).values():
            for operation in path_item.values():
                if not isinstance(operation, dict):
                    continue
                for parameter in operation.get("parameters", []):
                    if (
                        parameter.get("in") == "header"
                        and parameter.get("name") == "X-CSRF-Token"
                    ):
                        parameter["name"] = csrf_header_name
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi_schema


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

    if request.url.path in {
        "/api/v1/jobs/analyze",
        "/api/v1/matches/analyze",
        "/api/v1/recommendations/analyze",
        "/api/v1/interviews/generate",
    }:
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


@app.get("/ready")
def readiness_check() -> JSONResponse:
    """Check safe production configuration and PostgreSQL without AI calls."""
    try:
        validate_production_configuration()
        with get_engine().connect() as connection:
            if connection.execute(text("SELECT 1")).scalar_one() != 1:
                raise RuntimeError("readiness check failed")
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready"},
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        status_code=200,
        content={"status": "ready"},
        headers={"Cache-Control": "no-store"},
    )


