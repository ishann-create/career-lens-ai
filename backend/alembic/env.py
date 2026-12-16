"""Alembic environment for the isolated CareerLens application schema."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import URL

from app.core.config import get_database_settings
from app.db.migration import (
    create_migration_engine,
    migration_context_options,
    validate_migration_database,
)
from app.db.session import create_database_url
from app.models import metadata as target_metadata


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Models imported by app.models register themselves on this shared metadata.


def run_migrations_offline() -> None:
    """Generate SQL without opening a PostgreSQL connection."""
    settings = get_database_settings()
    database_url: URL = create_database_url(settings)
    context.configure(
        url=database_url.render_as_string(hide_password=True),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **migration_context_options(settings),
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations on a validated connection using a disposable pool."""
    settings = get_database_settings()
    connectable = create_migration_engine(settings)
    try:
        with connectable.connect() as connection:
            validate_migration_database(connection, settings)
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                **migration_context_options(settings),
            )

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
