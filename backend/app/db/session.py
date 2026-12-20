"""Lazy PostgreSQL engine and request-scoped synchronous sessions."""

from collections.abc import Generator
from threading import Lock

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DatabaseSettings, get_database_settings


_engine_lock = Lock()
_engine: Engine | None = None

SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)


def _is_neon_host(host: str | None) -> bool:
    """Recognize Neon endpoint hostnames without exposing any URL details."""
    return bool(host and host.lower().rstrip(".").endswith(".neon.tech"))


def create_database_url(
    settings: DatabaseSettings,
    *,
    prefer_direct: bool = False,
) -> URL:
    """Build a Psycopg URL, preserving URL query options and encoded secrets."""
    selected_url = None
    if prefer_direct:
        selected_url = settings.database_direct_url or settings.database_url
    else:
        selected_url = settings.database_url or settings.database_direct_url

    if selected_url is not None:
        try:
            url = make_url(selected_url.get_secret_value())
        except Exception:
            raise ValueError("The configured PostgreSQL URL is invalid.") from None
        if url.drivername == "postgres":
            url = url.set(drivername="postgresql")
        if url.drivername in {"postgresql", "postgresql+psycopg2"}:
            url = url.set(drivername="postgresql+psycopg")
        if url.drivername != "postgresql+psycopg":
            raise ValueError("The configured URL must use PostgreSQL.")
        if not url.host or not url.database:
            raise ValueError("The configured PostgreSQL URL is incomplete.")
    else:
        local_connection_values = (
            settings.db_host,
            settings.db_port,
            settings.db_name,
            settings.db_user,
            settings.db_password,
        )
        if not all(local_connection_values):
            raise ValueError("PostgreSQL connection settings are incomplete.")
        url = URL.create(
            drivername="postgresql+psycopg",
            username=settings.db_user,
            password=settings.db_password.get_secret_value(),
            host=settings.db_host,
            port=settings.db_port,
            database=settings.db_name,
        )

    query = dict(url.query)
    if settings.db_sslmode:
        query["sslmode"] = settings.db_sslmode
    if settings.db_sslrootcert:
        query["sslrootcert"] = settings.db_sslrootcert

    is_production_neon = (
        settings.app_env.strip().lower() == "production"
        and _is_neon_host(url.host)
    )
    configured_sslmode = query.get("sslmode")
    if isinstance(configured_sslmode, tuple):
        if len(configured_sslmode) != 1:
            raise ValueError("The configured PostgreSQL URL has ambiguous TLS settings.")
        configured_sslmode = configured_sslmode[0]
    if is_production_neon:
        if configured_sslmode is None:
            query["sslmode"] = "verify-full"
        elif configured_sslmode != "verify-full":
            raise ValueError("Production Neon connections require sslmode=verify-full.")
        else:
            query["sslmode"] = "verify-full"

    return url.set(query=query)


def _create_engine(settings: DatabaseSettings) -> Engine:
    """Create the shared pool without opening a network connection."""
    database_url = create_database_url(settings)
    pool_size = settings.db_pool_size
    max_overflow = settings.db_max_overflow
    if (
        settings.app_env.strip().lower() == "production"
        and _is_neon_host(database_url.host)
    ):
        # Keep a single worker within a small Neon Free connection budget even
        # when an older environment file still contains the local defaults.
        pool_size = min(pool_size, 2)
        max_overflow = min(max_overflow, 1)

    engine = create_engine(
        database_url,
        echo=False,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
        connect_args={
            "connect_timeout": settings.db_connect_timeout,
            # DB_SCHEMA is validated to contain only safe, unquoted identifiers.
            "options": f"-csearch_path={settings.db_schema}",
        },
    )
    # Unqualified future ORM tables are routed into the configured app schema.
    return engine.execution_options(schema_translate_map={None: settings.db_schema})


def get_engine() -> Engine:
    """Return one lazily created engine, safe to reuse across request threads."""
    global _engine
    if _engine is None:
        with _engine_lock:
            if _engine is None:
                settings = get_database_settings()
                _engine = _create_engine(settings)
    return _engine


def dispose_engine() -> None:
    """Dispose the connection pool on shutdown and allow clean reinitialization."""
    global _engine
    with _engine_lock:
        engine = _engine
        _engine = None
        if engine is not None:
            engine.dispose()


def get_db() -> Generator[Session, None, None]:
    """Yield one request-scoped session; callers control successful commits."""
    session = SessionLocal(bind=get_engine())
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
