"""Alembic configuration tests that never connect to PostgreSQL."""

import ast
import re
import shutil
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.pool import NullPool

from app.core.config import DatabaseSettings
from app.db import migration
from app.db.base import Base
from app.db.migration import migration_context_options, validate_migration_database


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG = BACKEND_DIR / "alembic.ini"


def settings(**overrides):
    values = {
        "app_env": "test",
        "db_host": "127.0.0.1",
        "db_port": 5432,
        "db_name": "synthetic_database",
        "db_user": "synthetic_migration_user",
        "db_password": "test%pass:/@?",
        "db_schema": "career_lens_test",
    }
    values.update(overrides)
    return DatabaseSettings(_env_file=None, **values)


def test_alembic_config_uses_stable_paths_without_a_database_url():
    config = Config(str(ALEMBIC_CONFIG))
    script_directory = ScriptDirectory.from_config(config)

    assert Path(script_directory.dir).resolve() == (BACKEND_DIR / "alembic").resolve()
    assert config.get_main_option("sqlalchemy.url") is None


def test_alembic_logging_preserves_existing_application_loggers():
    environment_path = BACKEND_DIR / "alembic" / "env.py"
    syntax_tree = ast.parse(environment_path.read_text(encoding="utf-8"))
    logging_calls = [
        node
        for node in ast.walk(syntax_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "fileConfig"
    ]

    assert len(logging_calls) == 1
    assert any(
        keyword.arg == "disable_existing_loggers"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False
        for keyword in logging_calls[0].keywords
    )


def test_migration_metadata_and_options_keep_scope_to_application_schema():
    from app import models

    options = migration_context_options(settings())

    assert models.metadata is Base.metadata
    assert Base.metadata.naming_convention["pk"] == "pk_%(table_name)s"
    assert options["version_table"] == "alembic_version"
    assert options["version_table_schema"] == "career_lens_test"
    # PostgreSQL search_path is set to this schema. Reflecting only the default
    # schema makes unqualified Base metadata match it and excludes other schemas.
    assert options["include_schemas"] is False
    assert options["compare_type"] is True
    assert options["compare_server_default"] is True


def test_version_table_is_excluded_in_default_schema_representation():
    include_name = migration_context_options(settings())["include_name"]

    assert include_name(
        "alembic_version", "table", {"schema_name": None}
    ) is False


def test_version_table_is_excluded_in_explicit_application_schema_representation():
    include_name = migration_context_options(settings())["include_name"]

    assert include_name(
        "alembic_version",
        "table",
        {"schema_name": "career_lens_test"},
    ) is False


def test_application_tables_remain_in_scope_and_unrelated_schemas_are_excluded():
    include_name = migration_context_options(settings())["include_name"]

    assert include_name("users", "table", {"schema_name": None}) is True
    assert include_name(
        "users", "table", {"schema_name": "career_lens_test"}
    ) is True
    assert include_name("users", "table", {"schema_name": "public"}) is False
    assert include_name("public", "schema", {}) is False


def test_migration_engine_uses_safe_url_null_pool_and_schema_search_path(monkeypatch):
    captured = {}
    expected_settings = settings()

    class EngineStub:
        pass

    def capture_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return EngineStub()

    monkeypatch.setattr(migration, "create_engine", capture_engine)

    engine = migration.create_migration_engine(expected_settings)

    assert isinstance(engine, EngineStub)
    assert captured["url"].password == "test%pass:/@?"
    assert "test%pass:/@?" not in str(captured["url"])
    assert captured["poolclass"] is NullPool
    assert captured["hide_parameters"] is True
    assert captured["connect_args"]["options"] == "-csearch_path=career_lens_test"


def test_migration_engine_prefers_direct_url_without_opening_connection(monkeypatch):
    expected = settings(
        database_url="postgresql://app_user:app-secret@pooler.example.test/appdb",
        database_direct_url=(
            "postgresql://migration_user:migration-secret@direct.example.test/appdb"
        ),
    )
    captured = {}

    class EngineStub:
        pass

    def capture_engine(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return EngineStub()

    monkeypatch.setattr(migration, "create_engine", capture_engine)
    result = migration.create_migration_engine(expected)

    assert isinstance(result, EngineStub)
    assert captured["url"].host == "direct.example.test"
    assert captured["url"].username == "migration_user"
    assert "migration-secret" not in str(captured["url"])


def test_migration_identity_uses_direct_url_when_db_fields_are_not_repeated():
    expected = DatabaseSettings(
        _env_file=None,
        app_env="production",
        db_schema="career_lens",
        database_url="postgresql://app_user:app-secret@pooler.example.test/appdb",
        database_direct_url=(
            "postgresql://migration_user:migration-secret@direct.example.test/migrationdb"
        ),
    )

    class FakeResult:
        def mappings(self):
            return self

        def one(self):
            return {
                "database_name": "migrationdb",
                "application_user": "migration_user",
                "schema_name": "career_lens",
                "schema_usage": True,
                "schema_create": True,
            }

    class FakeConnection:
        def execute(self, *_args, **_kwargs):
            return FakeResult()

    assert validate_migration_database(FakeConnection(), expected) is None


@pytest.mark.parametrize(
    "row",
    [
        {
            "database_name": "other_database",
            "application_user": "synthetic_migration_user",
            "schema_name": "career_lens_test",
            "schema_usage": True,
            "schema_create": True,
        },
        {
            "database_name": "synthetic_database",
            "application_user": "other_user",
            "schema_name": "career_lens_test",
            "schema_usage": True,
            "schema_create": True,
        },
        {
            "database_name": "synthetic_database",
            "application_user": "synthetic_migration_user",
            "schema_name": "public",
            "schema_usage": True,
            "schema_create": True,
        },
        {
            "database_name": "synthetic_database",
            "application_user": "synthetic_migration_user",
            "schema_name": "career_lens_test",
            "schema_usage": False,
            "schema_create": True,
        },
        {
            "database_name": "synthetic_database",
            "application_user": "synthetic_migration_user",
            "schema_name": "career_lens_test",
            "schema_usage": True,
            "schema_create": False,
        },
    ],
)
def test_migration_validation_rejects_wrong_database_identity(row):
    class FakeResult:
        def mappings(self):
            return self

        def one(self):
            return row

    class FakeConnection:
        def execute(self, *_args, **_kwargs):
            return FakeResult()

    with pytest.raises(RuntimeError, match="refused to run"):
        validate_migration_database(FakeConnection(), settings())


def test_migration_validation_accepts_expected_database_identity():
    expected = settings()

    class FakeResult:
        def mappings(self):
            return self

        def one(self):
            return {
                "database_name": expected.db_name,
                "application_user": expected.db_user,
                "schema_name": expected.db_schema,
                "schema_usage": True,
                "schema_create": True,
            }

    class FakeConnection:
        def execute(self, *_args, **_kwargs):
            return FakeResult()

    assert validate_migration_database(FakeConnection(), expected) is None


class _TransactionStub:
    def __init__(self, connection):
        self.connection = connection

    def __enter__(self):
        self.connection.transaction_active = True
        return self

    def __exit__(self, error_type, _error, _traceback):
        if error_type is None:
            self.connection.commit()
        else:
            self.connection.rollback()
        return False


class _MigrationConnectionStub:
    def __init__(self, row):
        self.row = row
        self.transaction_active = False
        self.committed_operations = []
        self.pending_operations = []
        self.commit_count = 0
        self.rollback_count = 0
        self.closed = False

    def in_transaction(self):
        """Match SQLAlchemy Connection.in_transaction(), which is a method."""
        return self.transaction_active

    def __enter__(self):
        return self

    def __exit__(self, error_type, _error, _traceback):
        if self.transaction_active:
            self.rollback()
        self.closed = True
        return False

    def execute(self, *_args, **_kwargs):
        # SQLAlchemy 2.x autobegins when the validation SELECT is executed.
        self.transaction_active = True
        row = self.row

        class Result:
            def mappings(self):
                return self

            def one(self):
                return row

        return Result()

    def begin(self):
        if self.transaction_active:
            raise AssertionError("Alembic must begin after the validation transaction ends.")
        return _TransactionStub(self)

    def commit(self):
        self.commit_count += 1
        self.committed_operations.extend(self.pending_operations)
        self.pending_operations.clear()
        self.transaction_active = False

    def rollback(self):
        self.rollback_count += 1
        self.pending_operations.clear()
        self.transaction_active = False


class _MigrationEngineStub:
    def __init__(self, connection):
        self.connection = connection
        self.disposed = False

    def connect(self):
        return self.connection

    def dispose(self):
        self.disposed = True


def _valid_migration_identity(expected):
    return {
        "database_name": expected.db_name,
        "application_user": expected.db_user,
        "schema_name": expected.db_schema,
        "schema_usage": True,
        "schema_create": True,
    }


def test_online_migration_commits_after_validation_and_closes_connection(monkeypatch):
    expected = settings()
    connection = _MigrationConnectionStub(_valid_migration_identity(expected))
    engine = _MigrationEngineStub(connection)
    monkeypatch.setattr(migration, "create_migration_engine", lambda _settings: engine)
    observed_transaction_states = []

    def migration_runner(migration_connection):
        observed_transaction_states.append(migration_connection.in_transaction())
        with migration_connection.begin():
            migration_connection.pending_operations.append("synthetic migration operation")

    migration.run_online_migrations(expected, migration_runner)

    assert observed_transaction_states == [False]
    assert connection.committed_operations == ["synthetic migration operation"]
    assert connection.commit_count == 2  # preflight SELECT, then migration transaction
    assert connection.rollback_count == 0
    assert connection.closed is True
    assert engine.disposed is True


def test_failed_online_migration_rolls_back_and_closes_connection(monkeypatch):
    expected = settings()
    connection = _MigrationConnectionStub(_valid_migration_identity(expected))
    engine = _MigrationEngineStub(connection)
    monkeypatch.setattr(migration, "create_migration_engine", lambda _settings: engine)

    def migration_runner(migration_connection):
        with migration_connection.begin():
            migration_connection.pending_operations.append("synthetic migration operation")
            raise RuntimeError("synthetic migration failure")

    with pytest.raises(RuntimeError, match="synthetic migration failure"):
        migration.run_online_migrations(expected, migration_runner)

    assert connection.committed_operations == []
    assert connection.commit_count == 1  # only the successful read-only preflight
    assert connection.rollback_count == 1
    assert connection.closed is True
    assert engine.disposed is True


def test_failed_preflight_is_rolled_back_without_running_migration(monkeypatch):
    expected = settings()
    invalid_identity = _valid_migration_identity(expected)
    invalid_identity["schema_name"] = "public"
    connection = _MigrationConnectionStub(invalid_identity)
    engine = _MigrationEngineStub(connection)
    monkeypatch.setattr(migration, "create_migration_engine", lambda _settings: engine)
    migration_started = False

    def migration_runner(_connection):
        nonlocal migration_started
        migration_started = True

    with pytest.raises(RuntimeError, match="refused to run"):
        migration.run_online_migrations(expected, migration_runner)

    assert migration_started is False
    assert connection.commit_count == 0
    assert connection.rollback_count == 1
    assert connection.closed is True
    assert engine.disposed is True


def set_synthetic_database_environment(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://synthetic_migration_user:offline%25synthetic-secret"
        "@127.0.0.1/synthetic_database",
    )
    monkeypatch.setenv(
        "DATABASE_DIRECT_URL",
        "postgresql://synthetic_migration_user:offline%25synthetic-secret"
        "@127.0.0.1/synthetic_database",
    )
    monkeypatch.setenv("DB_SSLMODE", "")
    monkeypatch.setenv("DB_SSLROOTCERT", "")
    for name, value in {
        "APP_ENV": "test",
        "DB_HOST": "127.0.0.1",
        "DB_PORT": "5432",
        "DB_NAME": "synthetic_database",
        "DB_USER": "synthetic_migration_user",
        "DB_PASSWORD": "offline%synthetic-secret",
        "DB_SCHEMA": "career_lens_test",
    }.items():
        monkeypatch.setenv(name, value)


def forbid_migration_engine_creation(monkeypatch):
    def unexpected_connection(_settings):
        raise AssertionError("Offline SQL generation must not create an engine.")

    monkeypatch.setattr(migration, "create_migration_engine", unexpected_connection)


def test_offline_sql_generation_supports_empty_history_without_database_engine(
    monkeypatch,
    capsys,
    tmp_path,
):
    set_synthetic_database_environment(monkeypatch)
    forbid_migration_engine_creation(monkeypatch)

    temporary_scripts = tmp_path / "empty_alembic"
    (temporary_scripts / "versions").mkdir(parents=True)
    shutil.copy2(BACKEND_DIR / "alembic" / "env.py", temporary_scripts / "env.py")
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("script_location", str(temporary_scripts))
    config.set_main_option("prepend_sys_path", str(BACKEND_DIR))

    command.upgrade(config, "head", sql=True)

    generated_sql = capsys.readouterr().out
    # Empty migration history correctly has no version-table DDL to emit.
    assert "BEGIN;" in generated_sql
    assert "COMMIT;" in generated_sql
    assert "alembic_version" not in generated_sql
    assert "offline%synthetic-secret" not in generated_sql
    assert "synthetic_migration_user" not in generated_sql


def test_initial_revision_offline_sql_keeps_version_table_and_targets_app_schema(
    monkeypatch,
    capsys,
):
    set_synthetic_database_environment(monkeypatch)
    forbid_migration_engine_creation(monkeypatch)
    config = Config(str(ALEMBIC_CONFIG))

    command.upgrade(config, "head", sql=True)

    generated_sql = capsys.readouterr().out
    expected_tables = {
        "users",
        "user_sessions",
        "resumes",
        "analyses",
        "recommendations",
        "interview_sessions",
        "interview_questions",
        "interview_answers",
        "skill_reviews",
    }

    assert "CREATE TABLE career_lens_test.alembic_version" in generated_sql
    assert "SET search_path TO career_lens_test;" in generated_sql
    assert generated_sql.index("SET search_path TO career_lens_test;") < generated_sql.index(
        "CREATE TABLE users "
    )
    assert "DROP TABLE" not in generated_sql
    assert len(re.findall(r"CREATE TABLE ", generated_sql)) == 10
    for table_name in expected_tables:
        assert f"CREATE TABLE {table_name} " in generated_sql

    expected_indexes = {
        "ix_resumes_user_created",
        "ix_user_sessions_user_expiry",
        "ix_analyses_user_created",
        "ix_analyses_user_resume",
        "ix_recommendations_user_analysis_created",
        "ix_interview_sessions_user_analysis_created",
        "ix_skill_reviews_user_analysis",
    }
    for index_name in expected_indexes:
        assert f"CREATE INDEX {index_name} " in generated_sql
    assert len(re.findall(r"CREATE INDEX ", generated_sql)) == 7
    assert (
        "ON resumes (user_id, created_at DESC)" in generated_sql
        and "ON analyses (user_id, created_at DESC)" in generated_sql
        and "ON recommendations (user_id, analysis_id, created_at DESC)"
        in generated_sql
        and "ON interview_sessions (user_id, analysis_id, created_at DESC)"
        in generated_sql
    )
    assert "offline%synthetic-secret" not in generated_sql

    from app.models import metadata

    for table in metadata.sorted_tables:
        for constraint in table.constraints:
            if constraint.name:
                assert constraint.name in generated_sql


def test_initial_revision_has_no_operations_on_alembic_version():
    revision_path = next(
        (BACKEND_DIR / "alembic" / "versions").glob("cb4b029e4cdd*.py")
    )
    revision_tree = ast.parse(revision_path.read_text(encoding="utf-8"))
    protected_operations = {"create_table", "drop_table", "alter_column"}

    for node in ast.walk(revision_tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr not in protected_operations or not node.args:
            continue
        first_argument = node.args[0]
        if isinstance(first_argument, ast.Constant):
            assert first_argument.value != "alembic_version"


def test_offline_sql_generation_uses_configured_schema_with_temporary_revision(
    monkeypatch,
    capsys,
    tmp_path,
):
    set_synthetic_database_environment(monkeypatch)
    forbid_migration_engine_creation(monkeypatch)

    temporary_scripts = tmp_path / "alembic"
    temporary_versions = temporary_scripts / "versions"
    temporary_versions.mkdir(parents=True)
    shutil.copy2(BACKEND_DIR / "alembic" / "env.py", temporary_scripts / "env.py")
    (temporary_versions / "temporary_revision.py").write_text(
        """from alembic import op
import sqlalchemy as sa

revision = 'temporary_revision'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table(
        'migration_probe',
        sa.Column('id', sa.Integer(), primary_key=True),
        schema='career_lens_test',
    )

def downgrade():
    op.drop_table('migration_probe', schema='career_lens_test')
""",
        encoding="utf-8",
    )

    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("script_location", str(temporary_scripts))
    config.set_main_option("prepend_sys_path", str(BACKEND_DIR))

    command.upgrade(config, "temporary_revision", sql=True)

    generated_sql = capsys.readouterr().out
    assert "CREATE TABLE career_lens_test.alembic_version" in generated_sql
    assert "CREATE TABLE career_lens_test.migration_probe" in generated_sql
    assert "offline%synthetic-secret" not in generated_sql
    assert "synthetic_migration_user" not in generated_sql
