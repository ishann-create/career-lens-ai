"""Health check for the configured application PostgreSQL database."""

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseConfigurationError, get_database_settings
from app.db.session import get_engine
from app.schemas.database import DatabaseHealthResponse
from app.security.dependencies import get_current_user


router = APIRouter(prefix="/api/v1/database", tags=["database"])
UNHEALTHY_RESPONSE = {"status": "unhealthy", "database": "unavailable"}


@router.get(
    "/health",
    dependencies=[Depends(get_current_user)],
    response_model=DatabaseHealthResponse,
    responses={
        503: {
            "model": DatabaseHealthResponse,
            "description": "Database is unavailable or does not match the configured application database.",
        }
    },
)
def database_health() -> DatabaseHealthResponse | JSONResponse:
    """Check connectivity and the selected database, role, schema, and access."""
    try:
        settings = get_database_settings()
        with get_engine().connect() as connection:
            selected = connection.execute(
                text(
                    "SELECT 1 AS check_value, current_database() AS database_name, "
                    "current_user AS application_user, current_schema() AS schema_name, "
                    "has_schema_privilege(current_user, :schema_name, 'USAGE') AS schema_usage"
                ),
                {"schema_name": settings.db_schema},
            ).mappings().one()

        expected_database = selected["database_name"] == settings.db_name
        expected_user = selected["application_user"] == settings.db_user
        expected_schema = selected["schema_name"] == settings.db_schema
        has_schema_access = selected["schema_usage"] is True
        if not (
            selected["check_value"] == 1
            and expected_database
            and expected_user
            and expected_schema
            and has_schema_access
        ):
            return JSONResponse(status_code=503, content=UNHEALTHY_RESPONSE)
    except (DatabaseConfigurationError, SQLAlchemyError):
        return JSONResponse(status_code=503, content=UNHEALTHY_RESPONSE)

    return DatabaseHealthResponse(status="healthy", database="connected")
