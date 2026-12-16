"""Helpers for safely running Alembic against the application schema."""

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.db.session import create_database_url


def create_migration_engine(settings: DatabaseSettings) -> Engine:
    """Create a short-lived, non-pooled engine for migration commands."""
    return create_engine(
        create_database_url(settings),
        poolclass=NullPool,
        echo=False,
        hide_parameters=True,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            # A validated identifier makes the application schema the sole search path.
            "options": f"-csearch_path={settings.db_schema}",
        },
    )


def validate_migration_database(
    connection: Connection,
    settings: DatabaseSettings,
) -> None:
    """Refuse migrations unless the expected database role and schema are active."""
    try:
        row = connection.execute(
            text(
                "SELECT current_database() AS database_name, "
                "current_user AS application_user, current_schema() AS schema_name, "
                "has_schema_privilege(current_user, :schema_name, 'USAGE') AS schema_usage, "
                "has_schema_privilege(current_user, :schema_name, 'CREATE') AS schema_create"
            ),
            {"schema_name": settings.db_schema},
        ).mappings().one()
    except SQLAlchemyError as error:
        raise RuntimeError(
            f"Cannot validate the migration database ({type(error).__name__})."
        ) from None

    if (
        row["database_name"] != settings.db_name
        or row["application_user"] != settings.db_user
        or row["schema_name"] != settings.db_schema
        or row["schema_usage"] is not True
        or row["schema_create"] is not True
    ):
        raise RuntimeError(
            "Alembic refused to run: the connected database, role, schema, "
            "or schema privileges do not match the configured application settings."
        )


def migration_context_options(settings: DatabaseSettings) -> dict[str, object]:
    """Return shared context options that restrict reflection to search_path."""
    return {
        "include_schemas": False,
        "version_table": "alembic_version",
        "version_table_schema": settings.db_schema,
        "compare_type": True,
        "compare_server_default": True,
    }
