"""Read-only connectivity diagnostic for an explicitly selected Neon env file."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Sequence

from dotenv import dotenv_values
from psycopg import NotSupportedError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, URL
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.db.session import create_database_url


class CloudDatabaseConfigurationError(RuntimeError):
    """Raised when the explicitly selected file is not a safe Neon target."""


class CloudDatabaseDiagnosticError(RuntimeError):
    """A sanitized diagnostic failure with a stable stage and exception class."""

    def __init__(self, stage: str, exception_class: str) -> None:
        self.stage = stage
        self.exception_class = exception_class
        super().__init__(f"stage={stage} exception={exception_class}")


def inspect_client_tls(sqlalchemy_connection: object) -> bool | None:
    """Read the negotiated client socket TLS state from Psycopg/libpq.

    Psycopg 3 exposes the underlying libpq connection as ``pgconn`` and libpq
    exposes ``ssl_in_use``. ``None`` means this client build cannot report it;
    successful connect with the enforced verify-full mode remains the security
    guarantee in that case.
    """
    proxy = getattr(sqlalchemy_connection, "connection", None)
    driver_connection = getattr(proxy, "driver_connection", None)
    pgconn = getattr(driver_connection, "pgconn", None)
    if pgconn is None:
        return None
    try:
        status = pgconn.ssl_in_use
    except (AttributeError, NotSupportedError):
        return None
    return status if isinstance(status, bool) else None


def inspect_server_tls(
    connection: Connection,
) -> tuple[dict[str, object] | None, str | None]:
    """Return supplementary PostgreSQL-side TLS observations, if available."""
    try:
        row = connection.execute(
            text(
                "SELECT ssl, version, cipher FROM pg_stat_ssl "
                "WHERE pid = pg_backend_pid()"
            )
        ).mappings().one()
    except Exception:
        # A Neon proxy may terminate client TLS before PostgreSQL sees the
        # connection. Lack of a server-side row must not override libpq status.
        return None, type(error).__name__
    return dict(row), None


def load_explicit_settings(env_file: Path) -> DatabaseSettings:
    """Load only values from the path supplied by the operator.

    Pydantic's automatic dotenv and process-environment lookup is disabled here
    so missing cloud values cannot silently fall back to local DB_* settings.
    """
    if not env_file.is_file():
        raise CloudDatabaseConfigurationError("The selected environment file is unavailable.")

    values = dotenv_values(env_file)
    if not values.get("APP_ENV"):
        raise CloudDatabaseConfigurationError("APP_ENV is missing in the selected file.")
    if not (values.get("DATABASE_URL") or values.get("DATABASE_DIRECT_URL")):
        raise CloudDatabaseConfigurationError(
            "A DATABASE_URL or DATABASE_DIRECT_URL is required; local fallback is disabled."
        )

    fields: dict[str, object] = {
        "_env_file": None,
        "app_env": values["APP_ENV"],
        "db_schema": values.get("DB_SCHEMA"),
        "database_url": values.get("DATABASE_URL"),
        "database_direct_url": values.get("DATABASE_DIRECT_URL"),
        "db_sslmode": values.get("DB_SSLMODE"),
        "db_sslrootcert": values.get("DB_SSLROOTCERT"),
        "db_host": values.get("DB_HOST"),
        "db_port": values.get("DB_PORT"),
        "db_name": values.get("DB_NAME"),
        "db_user": values.get("DB_USER"),
        "db_password": values.get("DB_PASSWORD"),
        "db_connect_timeout": values.get("DB_CONNECT_TIMEOUT", 5),
        "db_pool_size": values.get("DB_POOL_SIZE", 2),
        "db_max_overflow": values.get("DB_MAX_OVERFLOW", 1),
    }
    try:
        settings = DatabaseSettings(**fields)
    except Exception:
        # Pydantic error text can include input values; never forward it.
        raise CloudDatabaseConfigurationError(
            "The selected database configuration is invalid. Check required field names and types."
        ) from None

    if settings.app_env.strip().lower() != "production":
        raise CloudDatabaseConfigurationError(
            "The selected file must declare APP_ENV=production for a Neon diagnostic."
        )
    if settings.db_schema != "career_lens":
        raise CloudDatabaseConfigurationError(
            "The selected file must target the career_lens application schema."
        )
    return settings


def validate_neon_target(settings: DatabaseSettings) -> URL:
    """Require an explicit Neon URL and verified TLS before any connection."""
    if settings.database_url is None and settings.database_direct_url is None:
        raise CloudDatabaseConfigurationError("A managed DATABASE_URL is required.")
    try:
        url = create_database_url(settings, prefer_direct=True)
    except ValueError:
        raise CloudDatabaseConfigurationError(
            "The selected PostgreSQL URL or TLS configuration is invalid."
        ) from None
    if not url.host or not url.host.lower().rstrip(".").endswith(".neon.tech"):
        raise CloudDatabaseConfigurationError("The selected target is not a Neon endpoint.")
    sslmode = url.query.get("sslmode")
    if isinstance(sslmode, tuple):
        sslmode = sslmode[-1] if sslmode else None
    if sslmode != "verify-full":
        raise CloudDatabaseConfigurationError("Neon TLS must use sslmode=verify-full.")
    return url


def run_diagnostic(settings: DatabaseSettings, url: URL) -> None:
    """Run SELECT-only checks and print only non-secret status information."""
    configured_sslmode = url.query.get("sslmode")
    if isinstance(configured_sslmode, tuple):
        configured_sslmode = (
            configured_sslmode[0] if len(configured_sslmode) == 1 else None
        )
    if (
        not url.host
        or not url.host.lower().rstrip(".").endswith(".neon.tech")
        or configured_sslmode != "verify-full"
    ):
        raise CloudDatabaseDiagnosticError(
            "tls_configuration", "VerifiedNeonTlsRequired"
        )

    stage = "engine_creation"
    try:
        engine = create_engine(
            url,
            hide_parameters=True,
            poolclass=NullPool,
            connect_args={"connect_timeout": settings.db_connect_timeout},
        )
    except Exception as error:
        raise CloudDatabaseDiagnosticError(stage, type(error).__name__) from None

    try:
        stage = "connection"
        with engine.connect() as connection:
            stage = "connectivity_check"
            connection.execute(text("SELECT 1")).scalar_one()

            stage = "client_tls_inspection"
            client_tls = inspect_client_tls(connection)
            if client_tls is False:
                raise CloudDatabaseDiagnosticError(
                    "client_tls_inspection", "UnencryptedClientConnection"
                )

            stage = "database_identity_and_privileges"
            identity = connection.execute(
                text(
                    "SELECT current_database() AS database_name, current_user AS role_name, "
                    "to_regnamespace(:schema_name) IS NOT NULL AS schema_exists, "
                    "CASE WHEN to_regnamespace(:schema_name) IS NULL THEN false "
                    "ELSE has_schema_privilege(current_user, :schema_name, 'USAGE') "
                    "END AS schema_usage, "
                    "CASE WHEN to_regnamespace(:schema_name) IS NULL THEN false "
                    "ELSE has_schema_privilege(current_user, :schema_name, 'CREATE') "
                    "END AS schema_create, "
                    "has_database_privilege(current_user, current_database(), 'CREATE') "
                    "AS database_create, "
                    "(SELECT count(*) FROM pg_catalog.pg_class AS relation "
                    "JOIN pg_catalog.pg_namespace AS namespace "
                    "ON namespace.oid = relation.relnamespace "
                    "WHERE namespace.nspname = :schema_name "
                    "AND relation.relkind IN ('r', 'p') "
                    "AND relation.relname <> 'alembic_version') AS table_count, "
                    "to_regclass(:version_table) IS NOT NULL AS version_table_exists"
                ),
                {
                    "schema_name": settings.db_schema,
                    "version_table": f"{settings.db_schema}.alembic_version",
                },
            ).mappings().one()
            if (
                identity["database_name"] != url.database
                or identity["role_name"] != url.username
            ):
                raise CloudDatabaseDiagnosticError(
                    "database_identity_and_privileges", "DatabaseIdentityMismatch"
                )

            stage = "server_tls_observation"
            server_tls, server_tls_error = inspect_server_tls(connection)

            stage = "alembic_revision_check"
            revision = "unavailable"
            if identity["version_table_exists"]:
                # db_schema has passed the strict SQL identifier validator.
                revision_result = connection.execute(
                    text(
                        f'SELECT version_num FROM "{settings.db_schema}"."alembic_version" '
                        "LIMIT 1"
                    )
                )
                revision_value = revision_result.scalar_one_or_none()
                revision = revision_value or "not initialized"

            print("Neon connectivity: passed (SELECT 1)")
            ca_source = (
                "explicit file" if url.query.get("sslrootcert") else "libpq default CA store"
            )
            print(
                "TLS policy: libpq sslmode=verify-full; certificate chain and "
                "hostname verification succeeded; "
                f"CA: {ca_source}"
            )
            if client_tls is True:
                print("Client-to-proxy TLS: active (Psycopg/libpq negotiated state)")
            else:
                print(
                    "Client-to-proxy TLS: verify-full connection succeeded; "
                    "direct negotiated-state inspection unavailable"
                )
            if server_tls is None:
                error_label = (
                    f" ({server_tls_error})" if server_tls_error else ""
                )
                print(
                    "PostgreSQL-side pg_stat_ssl: unavailable"
                    f"{error_label} (supplementary check)"
                )
            elif server_tls.get("ssl") is True:
                print(
                    "PostgreSQL-side pg_stat_ssl: TLS active; "
                    f"protocol/cipher={server_tls.get('version')}/"
                    f"{server_tls.get('cipher')}"
                )
            else:
                print(
                    "PostgreSQL-side pg_stat_ssl: reports TLS inactive; "
                    "this is supplementary and may reflect proxy TLS termination"
                )
            print(f"Database: {identity['database_name']}")
            print(f"Role: {identity['role_name']}")
            schema_status = "present" if identity["schema_exists"] else "missing"
            print(f"Schema {settings.db_schema}: {schema_status}")
            print(
                "Schema privileges: "
                f"USAGE={bool(identity['schema_usage'])}, "
                f"CREATE={bool(identity['schema_create'])}"
            )
            print(f"Database CREATE privilege: {bool(identity['database_create'])}")
            print(f"Application tables: {identity['table_count']} found")

            print(f"Current Alembic revision: {revision}")
    except CloudDatabaseDiagnosticError:
        raise
    except Exception as error:
        raise CloudDatabaseDiagnosticError(stage, type(error).__name__) from None
    finally:
        try:
            engine.dispose()
        except Exception as error:
            raise CloudDatabaseDiagnosticError(
                "connection_cleanup", type(error).__name__
            ) from None


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--env-file",
        required=True,
        type=Path,
        help="Explicit production environment file to inspect (never auto-loaded).",
    )
    args = parser.parse_args(argv)

    try:
        settings = load_explicit_settings(args.env_file)
        url = validate_neon_target(settings)
        run_diagnostic(settings, url)
    except CloudDatabaseConfigurationError as error:
        print(
            "Cloud database diagnostic stopped: "
            f"stage=configuration exception={type(error).__name__}",
            file=sys.stderr,
        )
        return 2
    except CloudDatabaseDiagnosticError as error:
        print(f"Cloud database diagnostic failed: {error}", file=sys.stderr)
        return 2
    except Exception as error:
        # Do not print driver messages, URLs, SQL parameters, or credentials.
        print(
            f"Cloud database diagnostic failed ({type(error).__name__}).",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
