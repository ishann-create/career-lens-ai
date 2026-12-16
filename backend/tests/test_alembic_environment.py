"""Alembic configuration tests that never connect to PostgreSQL."""

from pathlib import Path
import shutil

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


def set_synthetic_database_environment(monkeypatch):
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
):
    set_synthetic_database_environment(monkeypatch)
    forbid_migration_engine_creation(monkeypatch)
    config = Config(str(ALEMBIC_CONFIG))

    command.upgrade(config, "head", sql=True)

    generated_sql = capsys.readouterr().out
    # Empty migration history correctly has no version-table DDL to emit.
    assert "BEGIN;" in generated_sql
    assert "COMMIT;" in generated_sql
    assert "alembic_version" not in generated_sql
    assert "offline%synthetic-secret" not in generated_sql
    assert "synthetic_migration_user" not in generated_sql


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
