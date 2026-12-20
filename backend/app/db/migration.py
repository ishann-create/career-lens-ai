"""Helpers for safely running Alembic against the application schema."""

from collections.abc import Callable

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.db.session import create_database_url


def create_migration_engine(settings: DatabaseSettings) -> Engine:
    """Create a short-lived, non-pooled engine for migration commands."""
    return create_engine(
        create_database_url(settings, prefer_direct=True),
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
    expected_url = create_database_url(settings, prefer_direct=True)
    if settings.database_url is not None or settings.database_direct_url is not None:
        expected_database = expected_url.database
        expected_user = expected_url.username
    else:
        expected_database = settings.db_name
        expected_user = settings.db_user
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
        row["database_name"] != expected_database
        or row["application_user"] != expected_user
        or row["schema_name"] != settings.db_schema
        or row["schema_usage"] is not True
        or row["schema_create"] is not True
    ):
        raise RuntimeError(
            "Alembic refused to run: the connected database, role, schema, "
            "or schema privileges do not match the configured application settings."
        )


def run_online_migrations(
    settings: DatabaseSettings,
    migration_runner: Callable[[Connection], None],
) -> None:
    """Validate the target, then let Alembic own the migration transaction."""
    connectable = create_migration_engine(settings)
    try:
        with connectable.connect() as connection:
            run_migrations_on_connection(connection, settings, migration_runner)
    finally:
        connectable.dispose()


def run_migrations_on_connection(
    connection: Connection,
    settings: DatabaseSettings,
    migration_runner: Callable[[Connection], None],
) -> None:
    """Validate a supplied connection before giving transaction ownership to Alembic."""
    validate_migration_database(connection, settings)

    # The validation SELECT starts SQLAlchemy's implicit transaction. End that
    # read-only transaction before Alembic configures and owns its transaction.
    if connection.in_transaction():
        connection.commit()

    migration_runner(connection)


def migration_context_options(settings: DatabaseSettings) -> dict[str, object]:
    """Return shared Alembic options for schema isolation and safe comparison."""
    version_table = "alembic_version"

    def include_name(
        name: str | None,
        type_: str,
        parent_names: dict[str, str | None],
    ) -> bool:
        """Ignore Alembic's own table and reject names outside our app schema."""
        schema_name = parent_names.get("schema_name")

        if type_ == "schema":
            return name in (None, settings.db_schema)

        if type_ == "table" and name == version_table:
            # Reflection may call this table either the default schema or fully
            # qualified, depending on the inspector and search_path.
            return False

        return schema_name in (None, settings.db_schema)

    return {
        "include_schemas": False,
        "include_name": include_name,
        "version_table": version_table,
        "version_table_schema": settings.db_schema,
        "compare_type": True,
        "compare_server_default": True,
    }
