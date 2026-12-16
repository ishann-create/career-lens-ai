"""Opt-in PostgreSQL tests for real CareerLens ORM constraints and cascades."""

import os
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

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


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def add_user(session: Session, email: str | None = None) -> User:
    user = User(
        full_name="Synthetic Integration User",
        email_normalized=email or f"{uuid4().hex}@example.test",
        password_hash="synthetic-hash-placeholder",
    )
    session.add(user)
    session.flush()
    return user


def add_resume(
    session: Session,
    user_id: UUID,
    *,
    file_type: str = "pdf",
    page_count: int | None = 2,
    file_size_bytes: int = 2048,
    word_count: int = 240,
) -> Resume:
    resume = Resume(
        user_id=user_id,
        original_filename=f"synthetic_{uuid4().hex}.{file_type}",
        file_type=file_type,
        file_size_bytes=file_size_bytes,
        page_count=page_count,
        word_count=word_count,
    )
    session.add(resume)
    session.flush()
    return resume


def add_analysis(
    session: Session,
    user_id: UUID,
    resume_id: UUID,
    **overrides,
) -> Analysis:
    values = {
        "user_id": user_id,
        "resume_id": resume_id,
        "target_job_title": "Synthetic Engineer Role",
        "overall_score": 82.5,
        "score_status": "complete",
        "required_skill_coverage": 80,
        "preferred_skill_coverage": 75,
        "semantic_similarity": 0.72,
        "semantic_component": 72,
        "scoring_version": "integration-test-v1",
        "snapshot_version": 1,
        "skill_snapshot": {"matched": ["Python"], "missing_required": []},
        "score_details": {"overall_weight": 0.5},
        "analysis_metadata": {"warnings": []},
    }
    values.update(overrides)
    analysis = Analysis(**values)
    session.add(analysis)
    session.flush()
    return analysis


def add_interview_session(
    session: Session,
    user_id: UUID,
    analysis_id: UUID,
    *,
    difficulty: str = "intermediate",
    question_count: int = 3,
    generated_question_count: int | None = None,
) -> InterviewSession:
    interview_session = InterviewSession(
        user_id=user_id,
        analysis_id=analysis_id,
        difficulty=difficulty,
        question_count=question_count,
        generated_question_count=(
            question_count
            if generated_question_count is None
            else generated_question_count
        ),
        generation_source="rule_based_fallback",
    )
    session.add(interview_session)
    session.flush()
    return interview_session


def add_question(
    session: Session,
    interview_session_id: UUID,
    position: int,
    *,
    hint: str | None = "Synthetic hint.",
    sample_answer: str | None = "Synthetic technical answer.",
) -> InterviewQuestion:
    question = InterviewQuestion(
        interview_session_id=interview_session_id,
        position=position,
        category="technical",
        skill_name="Python",
        skill_status="matched",
        question_text=f"How does synthetic Python example {position} work?",
        hint=hint,
        sample_answer=sample_answer,
    )
    session.add(question)
    session.flush()
    return question


def add_recommendation(
    session: Session,
    user_id: UUID,
    analysis_id: UUID,
    *,
    source: str = "ollama",
) -> Recommendation:
    recommendation = Recommendation(
        user_id=user_id,
        analysis_id=analysis_id,
        generation_source=source,
        model_name="synthetic-model" if source == "ollama" else None,
        content={"summary": "Synthetic recommendation content."},
        warnings=[],
    )
    session.add(recommendation)
    session.flush()
    return recommendation


def add_skill_review(
    session: Session,
    user_id: UUID,
    analysis_id: UUID,
    skill_key: str = "python",
    reviewed_at: datetime | None = None,
) -> SkillReview:
    review = SkillReview(
        user_id=user_id,
        analysis_id=analysis_id,
        skill_key=skill_key,
        skill_name=skill_key.title(),
        reviewed_at=reviewed_at,
    )
    session.add(review)
    session.flush()
    return review


def row_count(session: Session, model, **filters) -> int:
    statement = select(func.count()).select_from(model)
    for column_name, value in filters.items():
        statement = statement.where(getattr(model, column_name) == value)
    return session.scalar(statement) or 0


def test_user_uuid_defaults_timestamps_and_session_relationship(
    database_session: Session,
    synthetic_user: User,
    synthetic_user_session: UserSession,
):
    assert isinstance(synthetic_user.id, UUID)
    assert synthetic_user.is_active is True
    assert synthetic_user.created_at is not None
    assert synthetic_user.updated_at is not None
    assert synthetic_user_session.user_id == synthetic_user.id
    assert synthetic_user_session.created_at is not None
    assert synthetic_user_session in synthetic_user.sessions


@pytest.mark.parametrize(
    "email",
    ["duplicate@example.test", "DUPLICATE@example.test"],
)
def test_normalized_email_uniqueness_and_case_rules(
    database_session: Session,
    email: str,
):
    add_user(database_session, email="duplicate@example.test")
    database_session.add(
        User(
            full_name="Duplicate Synthetic User",
            email_normalized=email,
            password_hash="synthetic-hash-placeholder",
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()
    assert add_user(database_session).is_active is True


def test_user_required_fields_are_enforced_by_postgresql(database_session: Session):
    database_session.add(
        User(
            full_name=None,
            email_normalized=f"{uuid4().hex}@example.test",
            password_hash="synthetic-hash-placeholder",
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_session_token_uniqueness_and_expiration_constraints(
    database_session: Session,
    synthetic_user: User,
):
    token_hash = sha256(uuid4().bytes).digest()
    valid_expiration = datetime.now(timezone.utc) + timedelta(days=1)
    database_session.add_all(
        [
            UserSession(
                user_id=synthetic_user.id,
                token_hash=token_hash,
                expires_at=valid_expiration,
            ),
            UserSession(
                user_id=synthetic_user.id,
                token_hash=token_hash,
                expires_at=valid_expiration,
            ),
        ]
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_session_expiration_must_be_after_creation(
    database_session: Session,
    synthetic_user: User,
):
    database_session.add(
        UserSession(
            user_id=synthetic_user.id,
            token_hash=sha256(uuid4().bytes).digest(),
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_session_token_hash_must_be_a_sha256_length_digest(
    database_session: Session,
    synthetic_user: User,
):
    database_session.add(
        UserSession(
            user_id=synthetic_user.id,
            token_hash=b"x" * 31,
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_resume_pdf_and_docx_metadata_and_nullable_pages(
    database_session: Session,
    synthetic_user: User,
):
    pdf_resume = add_resume(database_session, synthetic_user.id)
    docx_resume = add_resume(
        database_session,
        synthetic_user.id,
        file_type="docx",
        page_count=None,
        word_count=0,
        file_size_bytes=1,
    )

    assert pdf_resume.page_count == 2
    assert docx_resume.page_count is None
    assert docx_resume.word_count == 0
    assert docx_resume.created_at is not None


@pytest.mark.parametrize(
    "field,value",
    [
        ("file_type", "txt"),
        ("file_size_bytes", 0),
        ("file_size_bytes", 5_242_881),
        ("page_count", 0),
        ("word_count", -1),
    ],
)
def test_resume_database_checks_reject_invalid_metadata(
    database_session: Session,
    synthetic_user: User,
    field: str,
    value,
):
    resume_values = {
        "user_id": synthetic_user.id,
        "original_filename": "synthetic_invalid_resume.pdf",
        "file_type": "pdf",
        "file_size_bytes": 1024,
        "page_count": 1,
        "word_count": 10,
    }
    resume_values[field] = value
    database_session.add(Resume(**resume_values))

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_analysis_scores_jsonb_and_scoring_version_persist(
    database_session: Session,
    synthetic_analysis: Analysis,
):
    database_session.commit()
    database_session.expire_all()

    persisted = database_session.get(Analysis, synthetic_analysis.id)
    assert persisted is not None
    assert persisted.scoring_version == "integration-test-v1"
    assert persisted.overall_score == 82.5
    assert persisted.skill_snapshot == {"matched": ["Python"], "missing_required": []}
    assert persisted.score_details == {"overall_weight": 0.5}
    assert persisted.analysis_metadata == {"warnings": []}


def test_analysis_allows_unavailable_nullable_metrics(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
):
    analysis = add_analysis(
        database_session,
        synthetic_user.id,
        synthetic_resume.id,
        score_status="partial",
        overall_score=None,
        required_skill_coverage=None,
        preferred_skill_coverage=None,
        semantic_similarity=None,
        semantic_component=None,
    )

    assert analysis.overall_score is None
    assert analysis.semantic_similarity is None


def test_analysis_accepts_documented_score_boundaries(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
):
    analysis = add_analysis(
        database_session,
        synthetic_user.id,
        synthetic_resume.id,
        overall_score=100,
        required_skill_coverage=0,
        preferred_skill_coverage=100,
        semantic_similarity=-1,
        semantic_component=0,
    )

    assert analysis.overall_score == 100
    assert analysis.required_skill_coverage == 0
    assert analysis.semantic_similarity == -1


@pytest.mark.parametrize(
    "field,value",
    [("overall_score", 100.01), ("semantic_similarity", 1.01)],
)
def test_analysis_score_boundaries_are_enforced_in_postgresql(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
    field: str,
    value: float,
):
    analysis_values = {
        "user_id": synthetic_user.id,
        "resume_id": synthetic_resume.id,
        "score_status": "complete",
        "overall_score": 80,
        "required_skill_coverage": 70,
        "preferred_skill_coverage": 60,
        "semantic_similarity": 0.5,
        "semantic_component": 50,
        "skill_snapshot": {},
        "score_details": {},
        "analysis_metadata": {},
    }
    analysis_values[field] = value
    database_session.add(Analysis(**analysis_values))

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_composite_ownership_foreign_key_rejects_another_users_resume(
    database_session: Session,
    synthetic_user: User,
    second_synthetic_user: User,
):
    other_users_resume = add_resume(database_session, second_synthetic_user.id)
    database_session.add(
        Analysis(
            user_id=synthetic_user.id,
            resume_id=other_users_resume.id,
            score_status="complete",
            skill_snapshot={},
            score_details={},
            analysis_metadata={},
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_analysis_foreign_key_rejects_a_missing_resume(
    database_session: Session,
    synthetic_user: User,
):
    database_session.add(
        Analysis(
            user_id=synthetic_user.id,
            resume_id=uuid4(),
            score_status="complete",
            skill_snapshot={},
            score_details={},
            analysis_metadata={},
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_recommendation_sources_jsonb_metadata_and_multiple_attempts(
    database_session: Session,
    synthetic_user: User,
    synthetic_analysis: Analysis,
):
    first = add_recommendation(
        database_session,
        synthetic_user.id,
        synthetic_analysis.id,
    )
    second = add_recommendation(
        database_session,
        synthetic_user.id,
        synthetic_analysis.id,
        source="rule_based_fallback",
    )

    assert first.content == {"summary": "Synthetic recommendation content."}
    assert first.generation_time_seconds is None
    assert first.model_name == "synthetic-model"
    assert second.generation_source == "rule_based_fallback"
    assert second.model_name is None
    assert len(synthetic_analysis.recommendations) == 2


def test_recommendation_composite_foreign_key_rejects_cross_user_analysis(
    database_session: Session,
    synthetic_user: User,
    second_synthetic_user: User,
    synthetic_analysis: Analysis,
):
    database_session.add(
        Recommendation(
            user_id=second_synthetic_user.id,
            analysis_id=synthetic_analysis.id,
            generation_source="ollama",
            content={"summary": "Synthetic cross-user attempt."},
        )
    )

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


@pytest.mark.parametrize("child_kind", ["interview_session", "skill_review"])
def test_analysis_child_composite_foreign_keys_reject_cross_user_links(
    database_session: Session,
    second_synthetic_user: User,
    synthetic_analysis: Analysis,
    child_kind: str,
):
    if child_kind == "interview_session":
        child = InterviewSession(
            user_id=second_synthetic_user.id,
            analysis_id=synthetic_analysis.id,
            difficulty="beginner",
            question_count=1,
            generated_question_count=1,
            generation_source="ollama",
        )
    else:
        child = SkillReview(
            user_id=second_synthetic_user.id,
            analysis_id=synthetic_analysis.id,
            skill_key="python",
            skill_name="Python",
        )
    database_session.add(child)

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


@pytest.mark.parametrize(
    "difficulty,question_count",
    [("beginner", 1), ("intermediate", 3), ("advanced", 5)],
)
def test_interview_difficulty_and_question_count_boundaries(
    database_session: Session,
    synthetic_user: User,
    synthetic_analysis: Analysis,
    difficulty: str,
    question_count: int,
):
    interview_session = add_interview_session(
        database_session,
        synthetic_user.id,
        synthetic_analysis.id,
        difficulty=difficulty,
        question_count=question_count,
    )

    assert interview_session.difficulty == difficulty
    assert interview_session.question_count == question_count
    assert interview_session.practice_status == "in_progress"
    assert interview_session.include_answers is True


@pytest.mark.parametrize(
    "field,value",
    [("difficulty", "expert"), ("question_count", 0), ("question_count", 6)],
)
def test_interview_session_checks_reject_invalid_configuration(
    database_session: Session,
    synthetic_user: User,
    synthetic_analysis: Analysis,
    field: str,
    value,
):
    values = {
        "user_id": synthetic_user.id,
        "analysis_id": synthetic_analysis.id,
        "difficulty": "beginner",
        "question_count": 3,
        "generated_question_count": 3,
        "generation_source": "ollama",
    }
    values[field] = value
    database_session.add(InterviewSession(**values))

    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_question_order_optional_fields_and_answer_progress_persist(
    database_session: Session,
    synthetic_question: InterviewQuestion,
    synthetic_interview_session: InterviewSession,
):
    second_question = add_question(
        database_session,
        synthetic_interview_session.id,
        2,
        hint=None,
        sample_answer=None,
    )
    speaking_answer = InterviewAnswer(
        question_id=second_question.id,
        answer_text=None,
        is_practiced=True,
        hint_viewed=True,
        sample_answer_viewed=False,
    )
    database_session.add(speaking_answer)
    database_session.commit()
    database_session.expire_all()

    ordered = database_session.scalars(
        select(InterviewQuestion)
        .where(InterviewQuestion.interview_session_id == synthetic_interview_session.id)
        .order_by(InterviewQuestion.position)
    ).all()
    persisted = database_session.get(InterviewAnswer, second_question.id)

    assert [question.position for question in ordered] == [1, 2]
    assert ordered[1].hint is None
    assert ordered[1].sample_answer is None
    assert persisted is not None
    assert persisted.answer_text is None
    assert persisted.is_practiced is True
    assert persisted.hint_viewed is True
    assert persisted.sample_answer_viewed is False
    assert synthetic_question.position == 1


def test_question_position_and_one_answer_constraints_are_enforced(
    database_session: Session,
    synthetic_question: InterviewQuestion,
    synthetic_interview_session: InterviewSession,
):
    database_session.add(
        InterviewQuestion(
            interview_session_id=synthetic_interview_session.id,
            position=synthetic_question.position,
            category="technical",
            skill_name="Python",
            skill_status="matched",
            question_text="A distinct question at a duplicate position?",
        )
    )
    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_question_id_allows_only_one_answer_row(
    database_session: Session,
    synthetic_question: InterviewQuestion,
):
    database_session.add_all(
        [
            InterviewAnswer(question_id=synthetic_question.id, answer_text="First synthetic answer."),
            InterviewAnswer(question_id=synthetic_question.id, answer_text="Second synthetic answer."),
        ]
    )
    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_skill_reviews_are_unique_per_analysis_and_do_not_change_scores(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
    synthetic_analysis: Analysis,
):
    score_before = synthetic_analysis.overall_score
    reviewed_at = datetime(2026, 1, 2, tzinfo=timezone.utc)
    review = add_skill_review(
        database_session,
        synthetic_user.id,
        synthetic_analysis.id,
        reviewed_at=reviewed_at,
    )
    second_analysis = add_analysis(
        database_session,
        synthetic_user.id,
        synthetic_resume.id,
    )
    second_review = add_skill_review(
        database_session,
        synthetic_user.id,
        second_analysis.id,
    )
    database_session.commit()
    database_session.refresh(synthetic_analysis)

    assert review.reviewed_at == reviewed_at
    assert review.created_at is not None
    assert second_review.analysis_id != review.analysis_id
    assert synthetic_analysis.overall_score == score_before


def test_duplicate_skill_review_is_rejected(database_session: Session, synthetic_analysis: Analysis):
    add_skill_review(
        database_session,
        synthetic_analysis.user_id,
        synthetic_analysis.id,
    )
    database_session.add(
        SkillReview(
            user_id=synthetic_analysis.user_id,
            analysis_id=synthetic_analysis.id,
            skill_key="python",
            skill_name="Python",
        )
    )
    with pytest.raises(IntegrityError):
        database_session.flush()
    database_session.rollback()


def test_postgresql_cascades_through_resume_analysis_and_user_owned_rows(
    database_session: Session,
    synthetic_user: User,
    second_synthetic_user: User,
    synthetic_user_session: UserSession,
):
    owned_resume = add_resume(database_session, synthetic_user.id)
    spare_resume = add_resume(database_session, synthetic_user.id)
    unrelated_resume = add_resume(database_session, second_synthetic_user.id)
    analysis = add_analysis(database_session, synthetic_user.id, owned_resume.id)
    recommendation = add_recommendation(database_session, synthetic_user.id, analysis.id)
    interview = add_interview_session(database_session, synthetic_user.id, analysis.id)
    question = add_question(database_session, interview.id, 1)
    answer = InterviewAnswer(question_id=question.id, answer_text="Synthetic answer.")
    review = add_skill_review(database_session, synthetic_user.id, analysis.id)
    database_session.add(answer)
    database_session.flush()

    analysis_id = analysis.id
    recommendation_id = recommendation.id
    interview_id = interview.id
    question_id = question.id
    resume_id = owned_resume.id
    spare_resume_id = spare_resume.id
    user_id = synthetic_user.id
    other_user_id = second_synthetic_user.id
    unrelated_resume_id = unrelated_resume.id
    review_id = review.id
    user_session_id = synthetic_user_session.id

    database_session.execute(
        text("DELETE FROM resumes WHERE id = :resume_id"),
        {"resume_id": resume_id},
    )
    database_session.expire_all()

    assert row_count(database_session, Analysis, id=analysis_id) == 0
    assert row_count(database_session, Recommendation, id=recommendation_id) == 0
    assert row_count(database_session, InterviewSession, id=interview_id) == 0
    assert row_count(database_session, InterviewQuestion, id=question_id) == 0
    assert row_count(database_session, InterviewAnswer, question_id=question_id) == 0
    assert row_count(database_session, SkillReview, id=review_id) == 0
    assert row_count(database_session, Resume, id=spare_resume_id) == 1

    database_session.execute(
        text("DELETE FROM users WHERE id = :user_id"),
        {"user_id": user_id},
    )
    database_session.expire_all()

    assert row_count(database_session, User, id=user_id) == 0
    assert row_count(database_session, UserSession, id=user_session_id) == 0
    assert row_count(database_session, Resume, id=spare_resume_id) == 0
    assert row_count(database_session, User, id=other_user_id) == 1
    assert row_count(database_session, Resume, id=unrelated_resume_id) == 1


def test_postgresql_cascades_interview_session_question_and_answer_rows(
    database_session: Session,
    synthetic_user: User,
    synthetic_analysis: Analysis,
):
    interview = add_interview_session(
        database_session,
        synthetic_user.id,
        synthetic_analysis.id,
    )
    first_question = add_question(database_session, interview.id, 1)
    second_question = add_question(database_session, interview.id, 2)
    database_session.add_all(
        [
            InterviewAnswer(question_id=first_question.id, answer_text="First synthetic answer."),
            InterviewAnswer(question_id=second_question.id, answer_text="Second synthetic answer."),
        ]
    )
    database_session.flush()

    interview_id = interview.id
    first_question_id = first_question.id
    second_question_id = second_question.id
    database_session.execute(
        text("DELETE FROM interview_questions WHERE id = :question_id"),
        {"question_id": first_question_id},
    )
    database_session.expire_all()
    assert row_count(database_session, InterviewAnswer, question_id=first_question_id) == 0
    assert row_count(database_session, InterviewQuestion, id=second_question_id) == 1

    database_session.execute(
        text("DELETE FROM interview_sessions WHERE id = :session_id"),
        {"session_id": interview_id},
    )
    database_session.expire_all()
    assert row_count(database_session, InterviewQuestion, id=second_question_id) == 0
    assert row_count(database_session, InterviewAnswer, question_id=second_question_id) == 0


def test_outer_test_transaction_rolls_back_rows_even_after_session_commit(
    integration_database_engine,
    integration_database_settings,
):
    from app.db.integration_safety import (
        release_read_transaction,
        validate_integration_database,
    )

    with integration_database_engine.connect() as connection:
        validate_integration_database(connection, integration_database_settings)
        release_read_transaction(connection)
        outer_transaction = connection.begin()
        session = Session(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        email = f"rollback-{uuid4().hex}@example.test"
        user = add_user(session, email=email)
        user_id = user.id
        session.commit()
        outer_transaction.rollback()
        session.close()

    with integration_database_engine.connect() as verification_connection:
        validate_integration_database(
            verification_connection,
            integration_database_settings,
        )
        count = verification_connection.scalar(
            select(func.count()).select_from(User).where(User.id == user_id)
        )
        assert count == 0
        release_read_transaction(verification_connection)
