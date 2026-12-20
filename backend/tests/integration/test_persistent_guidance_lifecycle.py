"""Opt-in PostgreSQL lifecycle coverage for persistent guidance and practice."""

import os
import pytest

from app.schemas.interview import InterviewDiagnostics, InterviewQuestion, InterviewResponse
from app.schemas.persistent_guidance import InterviewAnswerUpdate
from app.schemas.recommendation import ProjectIdea, RecommendationsResponse, ResumeImprovement
from app.services.persistent_guidance_service import (
    GuidanceNotFound,
    create_interview_session,
    delete_interview_session,
    delete_recommendation,
    get_interview_session,
    list_recommendations,
    save_recommendation,
    set_interview_status,
    update_interview_answer,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def _recommendations() -> RecommendationsResponse:
    return RecommendationsResponse(
        available=False,
        source="rule_based_fallback",
        model="synthetic-model",
        career_assessment="Synthetic recommendation content.",
        resume_improvements=[
            ResumeImprovement(suggestion="Add evidence only when accurate.", rationale="Examples help reviewers."),
            ResumeImprovement(suggestion="Clarify outcomes.", rationale="Specific outcomes are easier to assess."),
        ],
        learning_roadmap=[],
        project_ideas=[ProjectIdea(title="Practice app", description="Build a small demonstration app.", skills=["Python"])],
        generation_time_seconds=None,
        validation_status="fallback",
    )


def test_recommendation_and_interview_persistence_lifecycle(
    database_session, synthetic_user, synthetic_analysis
):
    recommendation = save_recommendation(
        database_session,
        analysis_id=synthetic_analysis.id,
        owner_id=synthetic_user.id,
        response=_recommendations(),
        warnings=["Synthetic warning."],
    )
    listed = list_recommendations(
        database_session, analysis_id=synthetic_analysis.id, owner_id=synthetic_user.id
    )
    assert len(listed) == 1
    assert listed[0].id == recommendation.id
    assert listed[0].source == "rule_based_fallback"
    assert listed[0].recommendations.available is False
    assert delete_recommendation(
        database_session, recommendation_id=recommendation.id, owner_id=synthetic_user.id
    ) is True
    assert list_recommendations(
        database_session, analysis_id=synthetic_analysis.id, owner_id=synthetic_user.id
    ) == []

    generated = InterviewResponse(
        job_title="Synthetic Engineer Role",
        difficulty="intermediate",
        requested_questions=1,
        total_questions=1,
        available=False,
        source="rule_based_fallback",
        model="synthetic-model",
        questions=[InterviewQuestion(
            id=1,
            category="practical",
            skill="Python",
            skill_status="matched",
            difficulty="intermediate",
            question="How would you test a small Python service?",
            hint="Choose one behavior and a useful assertion.",
            sample_answer=None,
        )],
        generation_time_seconds=None,
        warnings=["Synthetic question warning."],
        diagnostics=InterviewDiagnostics(),
    )
    interview = create_interview_session(
        database_session,
        analysis_id=synthetic_analysis.id,
        owner_id=synthetic_user.id,
        response=generated,
        include_answers=False,
    )
    assert interview.generated_question_count == 1
    assert interview.questions[0].sample_answer is None
    question_id = interview.questions[0].id

    saved = update_interview_answer(
        database_session,
        session_id=interview.id,
        question_id=question_id,
        owner_id=synthetic_user.id,
        update=InterviewAnswerUpdate(
            answer_text="I would test one expected behavior with a clear assertion.",
            is_practiced=True,
            hint_viewed=True,
        ),
    )
    assert saved.questions[0].answer.answer_text.startswith("I would test")
    assert saved.questions[0].answer.is_practiced is True
    assert saved.questions[0].answer.hint_viewed is True

    completed = set_interview_status(
        database_session, session_id=interview.id, owner_id=synthetic_user.id, completed=True
    )
    assert completed.status == "completed"
    assert completed.completed_at is not None
    resumed = set_interview_status(
        database_session, session_id=interview.id, owner_id=synthetic_user.id, completed=False
    )
    assert resumed.status == "in_progress"
    assert resumed.completed_at is None
    assert resumed.questions[0].answer.answer_text == saved.questions[0].answer.answer_text
    assert get_interview_session(
        database_session, session_id=interview.id, owner_id=synthetic_user.id
    ).questions[0].id == question_id
    assert delete_interview_session(
        database_session, session_id=interview.id, owner_id=synthetic_user.id
    ) is True
    with pytest.raises(GuidanceNotFound):
        get_interview_session(
            database_session, session_id=interview.id, owner_id=synthetic_user.id
        )
