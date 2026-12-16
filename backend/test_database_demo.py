"""Read-only diagnostics for the dedicated PostgreSQL integration database."""

__test__ = False  # This executable diagnostic is not a pytest test module.

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.db.integration_config import (
    IntegrationDatabaseConfigurationError,
    load_integration_database_settings,
)
from app.db.integration_safety import (
    IntegrationDatabaseSafetyError,
    create_integration_engine,
    release_read_transaction,
    validate_integration_database,
)
from app.models import metadata


VERSION_TABLE = "alembic_version"
EXPECTED_REVISION = "cb4b029e4cdd"


def main() -> int:
    """Report test database identity and migration state without making changes."""
    try:
        settings = load_integration_database_settings()
    except IntegrationDatabaseConfigurationError:
        print(
            "Test database configuration: FAILED. "
            "Check APP_ENV and TEST_DB_* in backend/.env.test."
        )
        return 1

    try:
        engine = create_integration_engine(settings)
    except Exception as error:
        print(f"Test database diagnostic: FAILED ({type(error).__name__}).")
        return 1

    try:
        with engine.connect() as connection:
            validate_integration_database(connection, settings)
            row = connection.execute(
                text(
                    "SELECT current_database() AS database_name, "
                    "current_user AS account_name, current_schema() AS schema_name, "
                    "current_setting('server_version') AS server_version, "
                    "has_schema_privilege(current_user, :schema_name, 'USAGE') AS schema_usage, "
                    "has_schema_privilege(current_user, :schema_name, 'CREATE') AS schema_create"
                ),
                {"schema_name": settings.schema_name},
            ).mappings().one()
            inspector = inspect(connection)
            actual_tables = set(
                inspector.get_table_names(schema=settings.schema_name)
            )
            expected_tables = set(metadata.tables)
            present_tables = expected_tables & actual_tables
            public_tables = set(inspector.get_table_names(schema="public"))
            misplaced_tables = (expected_tables | {VERSION_TABLE}) & public_tables

            if VERSION_TABLE in actual_tables:
                revision = connection.execute(
                    text(
                        f"SELECT version_num FROM "
                        f"{settings.schema_name}.{VERSION_TABLE}"
                    )
                ).scalar_one_or_none()
                migration_state = revision or "version table is empty/inconsistent"
            else:
                revision = None
                migration_state = "uninitialized (version table is absent)"

            print(f"Testing database: {row['database_name']}")
            print(f"Testing account: {row['account_name']}")
            print(f"Active schema: {row['schema_name']}")
            print(f"PostgreSQL server version: {row['server_version']}")
            print("Database safety checks: PASSED")
            print(f"Schema USAGE privilege: {'PASSED' if row['schema_usage'] else 'FAILED'}")
            print(f"Schema CREATE privilege: {'PASSED' if row['schema_create'] else 'FAILED'}")
            print(f"Alembic revision: {migration_state}")
            print(f"Application table count: {len(present_tables)} / {len(expected_tables)}")
            print(f"Alembic version table available: {VERSION_TABLE in actual_tables}")
            print(f"All expected application tables available: {present_tables == expected_tables}")
            print(f"Application tables in public: {len(misplaced_tables)}")
            if VERSION_TABLE not in actual_tables and not present_tables:
                print("Migration verification: NOT RUN; this database is uninitialized.")
            elif (
                VERSION_TABLE in actual_tables
                and revision == EXPECTED_REVISION
                and present_tables == expected_tables
                and not misplaced_tables
            ):
                print("Migration verification: PASSED")
            else:
                print("Migration verification: INCONSISTENT; inspect the reported schema state.")

            release_read_transaction(connection)
        return 0
    except (IntegrationDatabaseSafetyError, SQLAlchemyError) as error:
        print(f"Test database diagnostic: FAILED ({type(error).__name__}).")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
