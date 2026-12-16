"""Read-only checks for the configured PostgreSQL application account."""

import sys

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseConfigurationError, get_database_settings
from app.db.session import dispose_engine, get_engine


def main() -> int:
    """Print safe connection and privilege checks; return nonzero on failure."""
    try:
        settings = get_database_settings()
        with get_engine().connect() as connection:
            result = connection.execute(
                text(
                    "SELECT 1 AS check_value, current_database() AS database_name, "
                    "current_user AS application_user, current_schema() AS schema_name, "
                    "version() AS server_version, "
                    "has_schema_privilege(current_user, :schema_name, 'USAGE') AS schema_usage, "
                    "has_schema_privilege(current_user, :schema_name, 'CREATE') AS schema_create"
                ),
                {"schema_name": settings.db_schema},
            ).mappings().one()

        checks = {
            "database": result["database_name"] == settings.db_name,
            "account": result["application_user"] == settings.db_user,
            "schema": result["schema_name"] == settings.db_schema,
            "SELECT 1": result["check_value"] == 1,
            "schema USAGE privilege": result["schema_usage"] is True,
            "schema CREATE privilege": result["schema_create"] is True,
        }
        print("PostgreSQL read-only integration check")
        print(f"Database: {result['database_name']}")
        print(f"Account: {result['application_user']}")
        print(f"Schema: {result['schema_name']}")
        print(f"Server version: {result['server_version']}")
        for name, passed in checks.items():
            print(f"{name}: {'passed' if passed else 'failed'}")
        return 0 if all(checks.values()) else 1
    except DatabaseConfigurationError:
        print(
            "Database configuration is missing or invalid. Check backend/.env.example.",
            file=sys.stderr,
        )
        return 1
    except SQLAlchemyError as error:
        # Exception text may contain connection details; print only its type.
        print(
            f"Database check failed ({type(error).__name__}). "
            "Verify PostgreSQL settings and availability.",
            file=sys.stderr,
        )
        return 1
    finally:
        dispose_engine()


if __name__ == "__main__":
    raise SystemExit(main())
