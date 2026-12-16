"""Lazy PostgreSQL engine and request-scoped synchronous sessions."""

from collections.abc import Generator
from threading import Lock

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DatabaseSettings, get_database_settings


_engine_lock = Lock()
_engine: Engine | None = None

SessionLocal = sessionmaker(autoflush=False, expire_on_commit=False)


def create_database_url(settings: DatabaseSettings) -> URL:
    """Build a Psycopg 3 URL safely, including passwords with URL symbols."""
    return URL.create(
        drivername="postgresql+psycopg",
        username=settings.db_user,
        password=settings.db_password.get_secret_value(),
        host=settings.db_host,
        port=settings.db_port,
        database=settings.db_name,
    )


def _create_engine(settings: DatabaseSettings) -> Engine:
    """Create the shared pool without opening a network connection."""
    engine = create_engine(
        create_database_url(settings),
        echo=False,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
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
