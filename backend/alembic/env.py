"""Alembic environment for the isolated CareerLens application schema."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection, URL

from app.core.config import DatabaseSettings, get_database_settings
from app.db.migration import (
    migration_context_options,
    run_migrations_on_connection,
    run_online_migrations,
)
from app.db.integration_config import (
    IntegrationDatabaseSettings,
    TEST_DATABASE_HOST,
    TEST_DATABASE_NAME,
    TEST_DATABASE_PORT,
    TEST_DATABASE_SCHEMA,
    TEST_DATABASE_USER,
)
from app.db.integration_safety import validate_integration_database
from app.db.session import create_database_url
from app.models import metadata as target_metadata


config = context.config

if config.config_file_name is not None:
    # Alembic configures its own handlers, but must not disable application
    # loggers that may already exist in the process (for example pytest logs).
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# Models imported by app.models register themselves on this shared metadata.


def run_migrations_offline() -> None:
    """Generate SQL without opening a PostgreSQL connection."""
    if config.attributes.get("connection") is not None:
        raise RuntimeError("An injected live connection cannot be used in offline mode.")
    settings = config.attributes.get("database_settings")
    if settings is None:
        settings = get_database_settings()
    if not isinstance(settings, DatabaseSettings):
        raise RuntimeError("Alembic received invalid injected database settings.")
    database_url: URL = create_database_url(settings, prefer_direct=True)
    context.configure(
        url=database_url.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **migration_context_options(settings),
    )

    # Offline SQL has no connection-level search_path. Set it in the script so
    # unqualified application DDL targets the configured schema when executed.
    context.execute(f"SET search_path TO {settings.db_schema}")

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations on a validated connection using a disposable pool."""
    supplied_connection = config.attributes.get("connection")
    supplied_settings = config.attributes.get("database_settings")
    supplied_test_settings = config.attributes.get("integration_database_settings")

    if (
        supplied_connection is not None
        or supplied_settings is not None
        or supplied_test_settings is not None
    ):
        if supplied_connection is None or not isinstance(
            supplied_settings, DatabaseSettings
        ) or not isinstance(supplied_test_settings, IntegrationDatabaseSettings):
            raise RuntimeError(
                "Injected Alembic runs require a connection and validated test settings."
            )
        if (
            supplied_settings.app_env != "testing"
            or supplied_settings.db_host != TEST_DATABASE_HOST
            or supplied_settings.db_port != TEST_DATABASE_PORT
            or supplied_settings.db_name != TEST_DATABASE_NAME
            or supplied_settings.db_user != TEST_DATABASE_USER
            or supplied_settings.db_schema != TEST_DATABASE_SCHEMA
        ):
            raise RuntimeError(
                "Injected Alembic connections are restricted to the dedicated test database."
            )
        validate_integration_database(supplied_connection, supplied_test_settings)
        settings = supplied_settings
    else:
        settings = get_database_settings()

    def configure_and_run(connection: Connection) -> None:
        """Configure Alembic after the preflight transaction has ended."""
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            **migration_context_options(settings),
        )

        with context.begin_transaction():
            context.run_migrations()

    if supplied_connection is not None:
        run_migrations_on_connection(
            supplied_connection,
            settings,
            configure_and_run,
        )
    else:
        run_online_migrations(settings, configure_and_run)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
