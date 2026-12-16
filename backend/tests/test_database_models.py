"""PostgreSQL ORM metadata tests; none of these tests connect to a database."""

import warnings
from uuid import UUID

import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.exc import SAWarning
from sqlalchemy.orm import configure_mappers
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db.base import Base
from app.models import (
    Analysis,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    Recommendation,
    Resume,
    SkillReview,
    User,
    UserSession,
)


MODELS = (
    User,
    UserSession,
    Resume,
    Analysis,
    Recommendation,
    InterviewSession,
    InterviewQuestion,
    InterviewAnswer,
    SkillReview,
)
EXPECTED_TABLES = {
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


def constraints(model, constraint_type):
    return [item for item in model.__table__.constraints if isinstance(item, constraint_type)]


def test_all_nine_models_are_registered_on_the_shared_metadata():
    assert len(MODELS) == 9
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert all(model.metadata is Base.metadata for model in MODELS)
    assert all(model.__table__.schema is None for model in MODELS)


def test_uuid_primary_keys_are_python_uuids_with_server_generation():
    for model in MODELS:
        primary_key = next(iter(model.__table__.primary_key.columns))

        assert isinstance(primary_key.type, PostgreSQLUUID)
        assert primary_key.type.as_uuid is True
        assert primary_key.type.python_type is UUID

        if model is InterviewAnswer:
            # This key is the associated question's ID, not a separate entity ID.
            assert primary_key.name == "question_id"
            assert primary_key.server_default is None
            assert any(
                foreign_key.target_fullname == "interview_questions.id"
                for foreign_key in primary_key.foreign_keys
            )
            continue

        assert primary_key.server_default is not None
        assert "gen_random_uuid()" in str(primary_key.server_default.arg)
        compiled_table = str(
            CreateTable(model.__table__).compile(dialect=postgresql.dialect())
        )
        assert "DEFAULT gen_random_uuid()" in compiled_table


def test_analysis_resume_ownership_uses_the_composite_foreign_key():
    composite = next(
        item
        for item in constraints(Analysis, ForeignKeyConstraint)
        if item.name == "fk_analyses_user_resume"
    )

    assert list(composite.column_keys) == ["user_id", "resume_id"]
    assert [element.target_fullname for element in composite.elements] == [
        "resumes.user_id",
        "resumes.id",
    ]
    assert composite.ondelete == "CASCADE"
    assert any(
        isinstance(item, UniqueConstraint)
        and tuple(column.name for column in item.columns) == ("user_id", "id")
        for item in constraints(Resume, UniqueConstraint)
    )


@pytest.mark.parametrize(
    "model,expected_target",
    [
        (Recommendation, ["analyses.user_id", "analyses.id"]),
        (InterviewSession, ["analyses.user_id", "analyses.id"]),
        (SkillReview, ["analyses.user_id", "analyses.id"]),
    ],
)
def test_analysis_children_enforce_same_owner(model, expected_target):
    composite = next(
        item
        for item in constraints(model, ForeignKeyConstraint)
        if len(item.elements) == 2
    )

    assert [element.target_fullname for element in composite.elements] == expected_target
    assert composite.ondelete == "CASCADE"


def test_optional_resume_counts_and_unavailable_score_metrics_are_nullable():
    assert Resume.__table__.c.page_count.nullable is True
    assert Resume.__table__.c.word_count.nullable is False

    for name in (
        "overall_score",
        "required_skill_coverage",
        "preferred_skill_coverage",
        "semantic_similarity",
        "semantic_component",
    ):
        assert Analysis.__table__.c[name].nullable is True


def test_analysis_score_checks_preserve_each_backend_score_scale():
    sql = " ".join(str(item.sqltext) for item in constraints(Analysis, CheckConstraint))

    assert "overall_score BETWEEN 0 AND 100" in sql
    assert "required_skill_coverage BETWEEN 0 AND 100" in sql
    assert "preferred_skill_coverage BETWEEN 0 AND 100" in sql
    assert "semantic_similarity BETWEEN -1 AND 1" in sql
    assert "semantic_component BETWEEN 0 AND 100" in sql
    assert isinstance(Analysis.__table__.c.skill_snapshot.type, JSONB)
    assert isinstance(Analysis.__table__.c.score_details.type, JSONB)
    assert isinstance(Analysis.__table__.c.analysis_metadata.type, JSONB)


def test_email_and_session_token_hash_uniqueness_are_database_constraints():
    assert any(
        isinstance(item, UniqueConstraint)
        and tuple(column.name for column in item.columns) == ("email_normalized",)
        for item in constraints(User, UniqueConstraint)
    )
    email_check = " ".join(str(item.sqltext) for item in constraints(User, CheckConstraint))
    assert "lower(email_normalized)" in email_check

    assert any(
        isinstance(item, UniqueConstraint)
        and tuple(column.name for column in item.columns) == ("token_hash",)
        for item in constraints(UserSession, UniqueConstraint)
    )
    assert UserSession.__table__.c.token_hash.type.length == 32


def test_user_and_session_repr_do_not_expose_sensitive_values():
    email = "synthetic@example.test"
    password_hash = "synthetic-password-hash"
    user = User(email_normalized=email, password_hash=password_hash)
    session = UserSession(token_hash=b"x" * 32)

    assert email not in repr(user)
    assert password_hash not in repr(user)
    assert repr(session) == "<UserSession>"
    assert (b"x" * 32).hex() not in repr(session)


def test_question_answer_and_review_uniqueness_are_enforced():
    position_unique = next(
        item
        for item in constraints(InterviewQuestion, UniqueConstraint)
        if tuple(column.name for column in item.columns)
        == ("interview_session_id", "position")
    )
    assert position_unique.name == "uq_interview_questions_session_position"

    answer = InterviewAnswer.__table__
    assert answer.primary_key.columns.keys() == ["question_id"]
    assert answer.c.question_id.nullable is False
    assert any(
        fk.target_fullname == "interview_questions.id"
        and fk.ondelete == "CASCADE"
        for fk in answer.c.question_id.foreign_keys
    )

    skill_unique = next(
        item
        for item in constraints(SkillReview, UniqueConstraint)
        if tuple(column.name for column in item.columns) == ("analysis_id", "skill_key")
    )
    assert skill_unique.name == "uq_skill_reviews_analysis_skill"


def test_all_foreign_keys_use_documented_delete_rules():
    for model in MODELS:
        for foreign_key in model.__table__.foreign_keys:
            assert foreign_key.ondelete == "CASCADE"


def test_updated_timestamps_are_server_initialized_and_orm_managed():
    for model in (User, InterviewSession, InterviewAnswer, SkillReview):
        column = model.__table__.c.updated_at
        assert column.nullable is False
        assert column.server_default is not None
        assert column.onupdate is not None
    for model in (UserSession, Resume, Analysis, Recommendation, InterviewQuestion):
        assert "updated_at" not in model.__table__.c


def test_json_defaults_are_callable_and_independent():
    json_columns = (
        (Analysis, "skill_snapshot", dict),
        (Analysis, "score_details", dict),
        (Analysis, "analysis_metadata", dict),
        (Recommendation, "warnings", list),
        (InterviewSession, "warnings", list),
    )
    for model, name, expected_factory in json_columns:
        factory = model.__table__.c[name].default.arg
        assert callable(factory)

        # SQLAlchemy wraps callable defaults as context-aware callables.
        first_value = factory(None)
        second_value = factory(None)
        assert isinstance(first_value, expected_factory)
        assert isinstance(second_value, expected_factory)
        assert first_value is not second_value

        if expected_factory is dict:
            first_value["synthetic_key"] = "synthetic_value"
            assert second_value == {}
        else:
            first_value.append("synthetic_value")
            assert second_value == []


def test_mapper_configuration_and_relationship_back_populates_have_no_warnings():
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always", SAWarning)
        configure_mappers()

    assert not [warning for warning in seen if issubclass(warning.category, SAWarning)]

    assert User.sessions.property.back_populates == "user"
    assert User.resumes.property.back_populates == "user"
    assert User.analyses.property.back_populates == "user"
    assert Resume.analyses.property.back_populates == "resume"
    assert Analysis.recommendations.property.back_populates == "analysis"
    assert Analysis.interview_sessions.property.back_populates == "analysis"
    assert Analysis.skill_reviews.property.back_populates == "analysis"
    assert InterviewSession.questions.property.back_populates == "interview_session"
    assert InterviewQuestion.answer.property.back_populates == "question"
    assert InterviewQuestion.answer.property.uselist is False


def test_postgresql_ddl_compiles_without_public_schema_or_long_identifiers():
    dialect = postgresql.dialect()
    statements = []

    for model in MODELS:
        table = model.__table__
        statements.append(str(CreateTable(table).compile(dialect=dialect)))
        statements.extend(
            str(CreateIndex(index).compile(dialect=dialect))
            for index in table.indexes
        )
        for constraint in table.constraints:
            if constraint.name:
                assert len(constraint.name) <= 63
        for index in table.indexes:
            assert index.name is not None
            assert len(index.name) <= 63

    assert len(statements) == sum(1 + len(model.__table__.indexes) for model in MODELS)
    assert all("public." not in statement for statement in statements)
    assert all(
        "CREATE TABLE" in statement or "CREATE INDEX" in statement
        for statement in statements
    )


def test_runtime_engine_maps_default_schema_to_configured_application_schema(monkeypatch):
    from app.db import session as database_session

    captured = {}

    class EngineStub:
        def execution_options(self, **options):
            captured["execution_options"] = options
            return self

    monkeypatch.setattr(
        database_session,
        "create_engine",
        lambda url, **kwargs: captured.update(url=url, kwargs=kwargs) or EngineStub(),
    )
    from app.core.config import DatabaseSettings

    configured = DatabaseSettings(
        _env_file=None,
        app_env="test",
        db_host="localhost",
        db_port=5432,
        db_name="synthetic_database",
        db_user="synthetic_user",
        db_password="synthetic-password",
        db_schema="career_lens_test",
    )

    database_session._create_engine(configured)

    assert captured["execution_options"]["schema_translate_map"] == {
        None: "career_lens_test"
    }
    assert captured["kwargs"]["connect_args"]["options"] == "-csearch_path=career_lens_test"
    assert "synthetic-password" not in str(captured["url"])
