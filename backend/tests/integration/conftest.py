"""Safe, isolated fixtures for real PostgreSQL integration tests."""

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4
from types import SimpleNamespace

import pytest
from fastapi import Request
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.api import auth as auth_api
from app.db.integration_config import (
    IntegrationDatabaseSettings,
    load_integration_database_settings,
)
from app.db.integration_safety import (
    create_integration_engine,
    release_read_transaction,
    validate_integration_database,
)
from app.models import (
    Analysis,
    InterviewQuestion,
    InterviewSession,
    Resume,
    User,
    UserSession,
    metadata,
)
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.core.rate_limit_config import RateLimitSettings
from app.main import app
from app.security import cookies
from app.security import csrf as csrf_security
from app.security import dependencies as auth_dependencies
from app.security import rate_limit_dependencies
from app.security.csrf_dependencies import get_csrf_database
from app.security.rate_limiter import InMemoryRateLimiter
from app.services import login_service, registration_service


BACKEND_DIR = Path(__file__).resolve().parents[2]
ALEMBIC_CONFIG_PATH = BACKEND_DIR / "alembic.ini"
EXPECTED_REVISION = "cb4b029e4cdd"
VERSION_TABLE = "alembic_version"
EXPECTED_APPLICATION_TABLES = set(metadata.tables)
EXPECTED_SECONDARY_INDEXES = {
    index.name
    for table in metadata.tables.values()
    for index in table.indexes
}
ADVISORY_LOCK_NAME = "career-lens-ai-test-migration"


def _migration_config(
    connection: Connection,
    integration_settings: IntegrationDatabaseSettings,
) -> Config:
    config = Config(str(ALEMBIC_CONFIG_PATH))
    config.attributes["connection"] = connection
    config.attributes["database_settings"] = integration_settings.as_database_settings()
    config.attributes["integration_database_settings"] = integration_settings
    return config


def _application_schema_inventory(
    connection: Connection,
    settings: IntegrationDatabaseSettings,
) -> set[str]:
    inspector = inspect(connection)
    actual_tables = set(inspector.get_table_names(schema=settings.schema_name))
    unrelated_objects = (
        set(inspector.get_view_names(schema=settings.schema_name))
        | set(inspector.get_materialized_view_names(schema=settings.schema_name))
        | set(inspector.get_sequence_names(schema=settings.schema_name))
        | set(inspector.get_foreign_table_names(schema=settings.schema_name))
        | {item["name"] for item in inspector.get_enums(schema=settings.schema_name)}
    )

    if unrelated_objects:
        raise RuntimeError(
            "The dedicated test schema contains unexpected non-table objects; "
            "no migration was run."
        )

    application_names = EXPECTED_APPLICATION_TABLES | {VERSION_TABLE}
    unexpected_tables = actual_tables - application_names
    if unexpected_tables:
        raise RuntimeError(
            "The dedicated test schema contains unexpected tables; "
            "no schema-wide cleanup was attempted."
        )

    public_tables = set(inspector.get_table_names(schema="public"))
    misplaced_tables = public_tables & application_names
    if misplaced_tables:
        raise RuntimeError(
            "Application tables already exist in public; no migration was run."
        )

    return actual_tables


def _persisted_revision(connection: Connection, schema: str) -> str | None:
    return connection.execute(
        text(f"SELECT version_num FROM {schema}.{VERSION_TABLE}")
    ).scalar_one_or_none()


def _verify_persisted_migration(
    connection: Connection,
    settings: IntegrationDatabaseSettings,
) -> None:
    validate_integration_database(connection, settings)
    actual_tables = _application_schema_inventory(connection, settings)
    expected_tables = EXPECTED_APPLICATION_TABLES | {VERSION_TABLE}
    if actual_tables != expected_tables:
        raise RuntimeError(
            "The test schema does not contain exactly the expected migrated tables."
        )

    if _persisted_revision(connection, settings.schema_name) != EXPECTED_REVISION:
        raise RuntimeError("The expected Alembic revision was not persisted.")

    inspector = inspect(connection)
    actual_indexes = {
        index["name"]
        for table_name in EXPECTED_APPLICATION_TABLES
        for index in inspector.get_indexes(table_name, schema=settings.schema_name)
    }
    missing_indexes = EXPECTED_SECONDARY_INDEXES - actual_indexes
    if missing_indexes:
        raise RuntimeError("One or more expected application indexes are missing.")

    release_read_transaction(connection)


def _prepare_database(
    engine: Engine,
    settings: IntegrationDatabaseSettings,
) -> None:
    script = ScriptDirectory.from_config(Config(str(ALEMBIC_CONFIG_PATH)))
    heads = script.get_heads()
    if heads != [EXPECTED_REVISION]:
        raise RuntimeError("The checked-in Alembic history does not match the expected head.")
    if len(EXPECTED_APPLICATION_TABLES) != 9 or len(EXPECTED_SECONDARY_INDEXES) != 7:
        raise RuntimeError("The registered model inventory differs from the reviewed schema.")

    with engine.connect() as connection:
        validate_integration_database(connection, settings)
        release_read_transaction(connection)

        connection.execute(
            text("SELECT pg_advisory_lock(hashtext(:lock_name))"),
            {"lock_name": ADVISORY_LOCK_NAME},
        )
        connection.commit()

        actual_tables = _application_schema_inventory(connection, settings)
        if not actual_tables:
            release_read_transaction(connection)
            command.upgrade(
                _migration_config(connection, settings),
                EXPECTED_REVISION,
            )
        else:
            expected_tables = EXPECTED_APPLICATION_TABLES | {VERSION_TABLE}
            if actual_tables != expected_tables:
                raise RuntimeError(
                    "The test database has an incomplete migration state; "
                    "it was left unchanged."
                )
            release_read_transaction(connection)
            if _persisted_revision(connection, settings.schema_name) != EXPECTED_REVISION:
                raise RuntimeError(
                    "The test database is not at the expected revision; "
                    "it was left unchanged."
                )
            release_read_transaction(connection)

        if connection.in_transaction():
            connection.rollback()
            raise RuntimeError("Alembic returned with an uncommitted transaction.")

    # Persistence is checked from a new connection, independent of the migration one.
    with engine.connect() as verification_connection:
        _verify_persisted_migration(verification_connection, settings)


@pytest.fixture(scope="session")
def integration_database_settings() -> IntegrationDatabaseSettings:
    """Load settings only when an opted-in integration test requests them."""
    return load_integration_database_settings()


@pytest.fixture(scope="session")
def integration_database_engine(
    integration_database_settings: IntegrationDatabaseSettings,
) -> Iterator[Engine]:
    """Prepare and verify the dedicated test database, then dispose its engine."""
    engine = create_integration_engine(integration_database_settings)
    try:
        _prepare_database(engine, integration_database_settings)
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def database_connection(
    integration_database_engine: Engine,
    integration_database_settings: IntegrationDatabaseSettings,
) -> Iterator[Connection]:
    """Yield a guarded test connection and roll back its read-only preflight."""
    with integration_database_engine.connect() as connection:
        validate_integration_database(connection, integration_database_settings)
        release_read_transaction(connection)
        yield connection


@pytest.fixture
def database_session(
    database_connection: Connection,
) -> Iterator[Session]:
    """Roll back one isolated outer transaction, including application commits."""
    outer_transaction = database_connection.begin()
    session = Session(
        bind=database_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()
        if outer_transaction.is_active:
            outer_transaction.rollback()


@pytest.fixture
def auth_api_integration_context(
    monkeypatch: pytest.MonkeyPatch,
    database_session: Session,
):
    """Override API database dependencies with the isolated rollback session."""
    auth_settings = AuthSettings(
        _env_file=None,
        app_env="testing",
        session_expire_minutes=30,
    )
    csrf_settings = CsrfSettings(
        secret_key=b"I" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({"http://localhost:5173"}),
    )
    rate_settings = RateLimitSettings(
        hash_key=b"R" * 32,
        max_identities=10_000,
        login_ip_max=100,
        login_ip_window=60,
        login_account_max=100,
        login_account_window=300,
        registration_ip_max=100,
        registration_ip_window=600,
        csrf_ip_max=100,
        csrf_ip_window=60,
        resume_ip_max=100,
        resume_ip_window=60,
        read_ip_max=100,
        read_ip_window=60,
        recommendation_ip_max=100,
        recommendation_ip_window=60,
        interview_ip_max=100,
        interview_ip_window=60,
    )

    monkeypatch.setattr(cookies, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(csrf_security, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(registration_service, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(login_service, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(
        csrf_security.csrf_config,
        "get_csrf_settings",
        lambda: csrf_settings,
    )
    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: rate_settings,
    )

    def override_session():
        yield database_session

    def override_csrf_database(request: Request):
        from app.security.cookies import read_session_cookie

        if read_session_cookie(request) is None:
            yield None
        else:
            yield database_session

    def override_optional_logout_database(request: Request):
        from app.security.cookies import read_session_cookie

        if read_session_cookie(request) is None:
            yield None
        else:
            yield database_session

    dependency_keys = (
        auth_api.get_registration_db,
        auth_api.get_login_db,
        auth_dependencies.get_authenticated_db,
        auth_dependencies.get_logout_db,
        get_csrf_database,
        rate_limit_dependencies.get_rate_limiter,
    )
    previous = {
        dependency: app.dependency_overrides.get(dependency)
        for dependency in dependency_keys
    }
    for dependency in dependency_keys[:-1]:
        app.dependency_overrides[dependency] = (
            override_csrf_database
            if dependency is get_csrf_database
            else (
                override_optional_logout_database
                if dependency is auth_dependencies.get_logout_db
                else override_session
            )
        )
    limiter = InMemoryRateLimiter(max_identities=10_000)
    app.dependency_overrides[rate_limit_dependencies.get_rate_limiter] = lambda: limiter

    try:
        yield SimpleNamespace(
            auth_settings=auth_settings,
            csrf_settings=csrf_settings,
            rate_settings=rate_settings,
            database_session=database_session,
            limiter=limiter,
        )
    finally:
        for dependency, prior_override in previous.items():
            if prior_override is None:
                app.dependency_overrides.pop(dependency, None)
            else:
                app.dependency_overrides[dependency] = prior_override


@pytest.fixture
def synthetic_user(database_session: Session) -> User:
    user = User(
        full_name="Synthetic Integration User",
        email_normalized=f"{uuid4().hex}@example.test",
        password_hash="synthetic-hash-placeholder",
    )
    database_session.add(user)
    database_session.flush()
    return user


@pytest.fixture
def second_synthetic_user(database_session: Session) -> User:
    user = User(
        full_name="Second Synthetic User",
        email_normalized=f"{uuid4().hex}@example.test",
        password_hash="synthetic-hash-placeholder",
    )
    database_session.add(user)
    database_session.flush()
    return user


@pytest.fixture
def synthetic_resume(database_session: Session, synthetic_user: User) -> Resume:
    resume = Resume(
        user_id=synthetic_user.id,
        original_filename="synthetic_resume.pdf",
        file_type="pdf",
        file_size_bytes=2048,
        page_count=2,
        word_count=240,
    )
    database_session.add(resume)
    database_session.flush()
    return resume


@pytest.fixture
def synthetic_analysis(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
) -> Analysis:
    analysis = Analysis(
        user_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        target_job_title="Synthetic Engineer Role",
        overall_score=82.5,
        score_status="complete",
        required_skill_coverage=80,
        preferred_skill_coverage=75,
        semantic_similarity=0.72,
        semantic_component=72,
        scoring_version="integration-test-v1",
        snapshot_version=1,
        skill_snapshot={"matched": ["Python"], "missing_required": []},
        score_details={"overall_weight": 0.5},
        analysis_metadata={"warnings": []},
    )
    database_session.add(analysis)
    database_session.flush()
    return analysis


@pytest.fixture
def synthetic_user_session(
    database_session: Session,
    synthetic_user: User,
) -> UserSession:
    from datetime import datetime, timedelta, timezone
    from hashlib import sha256

    session_row = UserSession(
        user_id=synthetic_user.id,
        token_hash=sha256(uuid4().bytes).digest(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=1),
    )
    database_session.add(session_row)
    database_session.flush()
    return session_row


@pytest.fixture
def synthetic_interview_session(
    database_session: Session,
    synthetic_user: User,
    synthetic_analysis: Analysis,
) -> InterviewSession:
    interview_session = InterviewSession(
        user_id=synthetic_user.id,
        analysis_id=synthetic_analysis.id,
        difficulty="intermediate",
        question_count=3,
        generated_question_count=3,
        generation_source="rule_based_fallback",
    )
    database_session.add(interview_session)
    database_session.flush()
    return interview_session


@pytest.fixture
def synthetic_question(
    database_session: Session,
    synthetic_interview_session: InterviewSession,
) -> InterviewQuestion:
    question = InterviewQuestion(
        interview_session_id=synthetic_interview_session.id,
        position=1,
        category="technical",
        skill_name="Python",
        skill_status="matched",
        question_text="How do Python dictionaries store keyed values?",
    )
    database_session.add(question)
    database_session.flush()
    return question
