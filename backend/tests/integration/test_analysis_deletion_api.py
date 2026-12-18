"""Opt-in PostgreSQL deletion and database-cascade coverage."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.main import app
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
from app.repositories.analyses import create_analysis
from app.repositories.analysis_types import ResumeMetadataInput
from app.repositories.resumes import create_resume_metadata
from app.security.csrf import generate_csrf_token
from app.security.tokens import generate_session_token, hash_session_token
from app.services.analysis_deletion_service import (
    AnalysisDeletionUnavailable,
    delete_saved_analysis,
)
from workspace_auth import configure_workspace_client


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def _count(session: Session, model, column, value) -> int:
    return session.scalar(
        select(func.count()).select_from(model).where(column == value)
    )


def test_delete_analysis_cascades_children_and_preserves_unrelated_data(
    auth_api_integration_context,
    database_session: Session,
    synthetic_user: User,
    second_synthetic_user: User,
    synthetic_resume: Resume,
    sample_analysis_data,
):
    target = create_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        data=sample_analysis_data,
    )
    same_owner_analysis = create_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        data=sample_analysis_data,
    )
    other_resume = create_resume_metadata(
        database_session,
        owner_id=second_synthetic_user.id,
        metadata=ResumeMetadataInput(
            file_type="docx", file_size_bytes=1024, page_count=1, word_count=80
        ),
    )
    other_analysis = create_analysis(
        database_session,
        owner_id=second_synthetic_user.id,
        resume_id=other_resume.id,
        data=sample_analysis_data,
    )

    recommendation = Recommendation(
        user_id=synthetic_user.id,
        analysis_id=target.id,
        generation_source="rule_based_fallback",
        model_name=None,
        content={"summary": "Synthetic recommendation."},
        warnings=[],
    )
    interview = InterviewSession(
        user_id=synthetic_user.id,
        analysis_id=target.id,
        difficulty="intermediate",
        question_count=1,
        generated_question_count=1,
        generation_source="rule_based_fallback",
        warnings=[],
    )
    database_session.add_all([recommendation, interview])
    database_session.flush()
    question = InterviewQuestion(
        interview_session_id=interview.id,
        position=1,
        category="technical",
        skill_name="Python",
        skill_status="matched",
        question_text="How does a Python dictionary store a value?",
        hint="Consider key lookup.",
        sample_answer="A dictionary maps keys to values.",
    )
    review = SkillReview(
        user_id=synthetic_user.id,
        analysis_id=target.id,
        skill_key="python",
        skill_name="Python",
    )
    database_session.add_all([question, review])
    database_session.flush()
    answer = InterviewAnswer(
        question_id=question.id,
        answer_text="Synthetic answer.",
        is_practiced=True,
    )
    database_session.add(answer)
    database_session.flush()

    # Save scalar identifiers before the API commits and PostgreSQL cascades
    # remove the related ORM rows. Expired deleted instances cannot be read.
    target_id = target.id
    same_owner_analysis_id = same_owner_analysis.id
    other_analysis_id = other_analysis.id
    question_id = question.id
    user_id = synthetic_user.id
    second_user_id = second_synthetic_user.id
    resume_id = synthetic_resume.id
    other_resume_id = other_resume.id

    token = generate_session_token(settings=auth_api_integration_context.auth_settings)
    now = datetime.now(UTC)
    user_session = UserSession(
        user_id=synthetic_user.id,
        token_hash=hash_session_token(token),
        created_at=now,
        expires_at=now + timedelta(hours=1),
    )
    database_session.add(user_session)
    database_session.flush()
    user_session_id = user_session.id
    csrf_token = generate_csrf_token(
        session_token=token,
        settings=auth_api_integration_context.csrf_settings,
    )

    with TestClient(app) as client:
        client.cookies.set(
            auth_api_integration_context.auth_settings.session_cookie_name,
            token,
            path=auth_api_integration_context.auth_settings.cookie_path,
        )
        client.cookies.set(
            auth_api_integration_context.csrf_settings.cookie_name,
            csrf_token,
            path=auth_api_integration_context.auth_settings.cookie_path,
        )
        client.headers.update(
            {
                "Origin": "http://localhost:5173",
                auth_api_integration_context.csrf_settings.header_name: csrf_token,
            }
        )
        deleted = client.delete(f"/api/v1/analyses/{target_id}")
        repeated = client.delete(f"/api/v1/analyses/{target_id}")
        foreign = client.delete(f"/api/v1/analyses/{other_analysis_id}")
        detail = client.get(f"/api/v1/analyses/{target_id}")
        history = client.get("/api/v1/analyses")

    assert deleted.status_code == 204 and deleted.content == b""
    assert deleted.headers["cache-control"] == "no-store"
    assert repeated.status_code == 404
    assert repeated.json() == {"detail": "Saved analysis not found."}
    assert foreign.status_code == 404
    assert foreign.json() == repeated.json()
    assert detail.status_code == 404
    assert history.status_code == 200
    assert history.json()["total_items"] == 1
    assert history.json()["items"][0]["id"] == str(same_owner_analysis_id)

    database_session.expire_all()
    assert _count(database_session, Analysis, Analysis.id, target_id) == 0
    assert _count(database_session, Recommendation, Recommendation.analysis_id, target_id) == 0
    assert _count(database_session, InterviewSession, InterviewSession.analysis_id, target_id) == 0
    assert _count(database_session, InterviewQuestion, InterviewQuestion.id, question_id) == 0
    assert _count(database_session, InterviewAnswer, InterviewAnswer.question_id, question_id) == 0
    assert _count(database_session, SkillReview, SkillReview.analysis_id, target_id) == 0

    # Analysis deletion retains Resume metadata; deleting this parent would
    # cascade into same_owner_analysis, so the endpoint never removes it.
    assert _count(database_session, Resume, Resume.id, resume_id) == 1
    assert _count(database_session, Analysis, Analysis.id, same_owner_analysis_id) == 1
    assert _count(database_session, User, User.id, user_id) == 1
    assert _count(database_session, UserSession, UserSession.id, user_session_id) == 1
    assert _count(database_session, Analysis, Analysis.id, other_analysis_id) == 1
    assert _count(database_session, User, User.id, second_user_id) == 1
    assert _count(database_session, Resume, Resume.id, other_resume_id) == 1


def test_failed_delete_commit_rolls_back_analysis(
    database_session: Session,
    synthetic_user: User,
    synthetic_resume: Resume,
    sample_analysis_data,
):
    analysis = create_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        data=sample_analysis_data,
    )
    analysis_id = analysis.id
    recommendation = Recommendation(
        user_id=synthetic_user.id,
        analysis_id=analysis_id,
        generation_source="rule_based_fallback",
        model_name=None,
        content={"summary": "Synthetic recommendation."},
        warnings=[],
    )
    database_session.add(recommendation)
    database_session.flush()
    recommendation_id = recommendation.id

    # Keep setup in the fixture's outer transaction while beginning a fresh
    # savepoint for the deletion whose commit failure is simulated below.
    database_session.commit()

    def fail_commit(_session):
        raise SQLAlchemyError("Synthetic commit failure.")

    event.listen(database_session, "before_commit", fail_commit)
    try:
        with pytest.raises(AnalysisDeletionUnavailable):
            delete_saved_analysis(
                database_session,
                analysis_id=analysis_id,
                owner_id=synthetic_user.id,
            )
    finally:
        event.remove(database_session, "before_commit", fail_commit)

    assert database_session.scalar(
        select(Analysis.id).where(Analysis.id == analysis_id)
    ) == analysis_id
    assert database_session.scalar(
        select(Recommendation.id).where(Recommendation.id == recommendation_id)
    ) == recommendation_id
