"""Connection guards and engine helpers for isolated database integration tests."""

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.db.integration_config import IntegrationDatabaseSettings
from app.db.session import create_database_url


DEVELOPMENT_DATABASE_NAME = "career_lens_ai"
DEVELOPMENT_DATABASE_USER = "career_lens_user"
SUPERUSER_NAME = "postgres"


class IntegrationDatabaseSafetyError(RuntimeError):
    """Raised when a live connection is not the isolated test target."""


def create_integration_engine(settings: IntegrationDatabaseSettings) -> Engine:
    """Create a non-pooled engine using only validated TEST_DB_* values."""
    database_settings = settings.as_database_settings()
    return create_engine(
        create_database_url(database_settings),
        poolclass=NullPool,
        echo=False,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.connect_timeout,
            "options": f"-csearch_path={settings.schema_name}",
        },
    )


def validate_integration_database(
    connection: Connection,
    settings: IntegrationDatabaseSettings,
) -> None:
    """Fail closed unless the live connection is the local, least-privilege test DB."""
    try:
        row = connection.execute(
            text(
                "SELECT current_database() AS database_name, "
                "current_user AS application_user, session_user AS login_user, "
                "current_schema() AS schema_name, "
                "has_schema_privilege(current_user, :schema_name, 'USAGE') AS schema_usage, "
                "has_schema_privilege(current_user, :schema_name, 'CREATE') AS schema_create, "
                "COALESCE((SELECT rolsuper FROM pg_catalog.pg_roles "
                "WHERE rolname = current_user), TRUE) AS is_superuser"
            ),
            {"schema_name": settings.schema_name},
        ).mappings().one()
    except SQLAlchemyError as error:
        raise IntegrationDatabaseSafetyError(
            f"Unable to verify the isolated test database ({type(error).__name__})."
        ) from None

    safe_identity = (
        row["database_name"] == settings.database
        and row["database_name"] != DEVELOPMENT_DATABASE_NAME
        and row["application_user"] == settings.username
        and row["application_user"] != DEVELOPMENT_DATABASE_USER
        and row["application_user"] != SUPERUSER_NAME
        and row["login_user"] == settings.username
        and row["login_user"] != DEVELOPMENT_DATABASE_USER
        and row["login_user"] != SUPERUSER_NAME
        and row["schema_name"] == settings.schema_name
        and row["schema_usage"] is True
        and row["schema_create"] is True
        and row["is_superuser"] is False
    )
    if not safe_identity:
        raise IntegrationDatabaseSafetyError(
            "Connection rejected: it is not the expected non-superuser test account "
            "with the required test schema privileges."
        )


def release_read_transaction(connection: Connection) -> None:
    """End read-only identity/inspection queries before migration work begins."""
    if connection.in_transaction():
        connection.rollback()
