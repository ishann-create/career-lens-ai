"""Persistence services for versioned career guidance and interview practice."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Analysis,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    Recommendation,
)
from app.schemas.analysis_history import SavedAnalysisDetail
from app.schemas.interview import InterviewResponse
from app.schemas.persistent_guidance import (
    InterviewAnswerUpdate,
    PersistentInterviewQuestion,
    PersistentInterviewSession,
    RecentPreparation,
    SavedRecommendation,
)
from app.schemas.recommendation import RecommendationsResponse


class GuidanceUnavailable(RuntimeError):
    """A saved guidance operation failed without a safe public detail."""


class GuidanceNotFound(LookupError):
    """The requested analysis, recommendation, or session is not owned."""


class StoredGuidanceInvalid(ValueError):
    """A persisted allowlisted payload failed its schema validation."""


def _owned_analysis(session: Session, analysis_id: UUID, owner_id: UUID) -> Analysis:
    row = session.scalar(
        select(Analysis).where(Analysis.id == analysis_id, Analysis.user_id == owner_id)
    )
    if row is None:
        raise GuidanceNotFound
    return row


def save_recommendation(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
    response: RecommendationsResponse,
    warnings: list[str],
) -> SavedRecommendation:
    """Persist a validated result as a new immutable recommendation version."""
    if response.source not in {"ollama", "groq", "rule_based_fallback"}:
        raise ValueError("Unsupported recommendation source.")
    if response.available != (response.source in {"ollama", "groq"}):
        raise ValueError("Recommendation provenance is inconsistent.")
    try:
        _owned_analysis(session, analysis_id, owner_id)
        row = Recommendation(
            user_id=owner_id,
            analysis_id=analysis_id,
            generation_source=response.source,
            model_name=response.model[:100] if response.model else None,
            content=response.model_dump(mode="json"),
            content_version=1,
            generation_time_seconds=response.generation_time_seconds,
            warnings=list(warnings),
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _recommendation_dto(row)
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def _recommendation_dto(row: Recommendation) -> SavedRecommendation:
    try:
        if row.content_version != 1:
            raise ValueError("Unsupported recommendation content version")
        content_fields = set(RecommendationsResponse.model_fields)
        if not isinstance(row.content, dict) or set(row.content) != content_fields:
            raise ValueError("Stored recommendation fields do not match version one")
        nested_fields = {
            "resume_improvements": {"suggestion", "rationale"},
            "learning_roadmap": {
                "skill", "priority", "requirement_type", "reason",
                "suggested_foundations", "action",
            },
            "project_ideas": {"title", "description", "skills"},
        }
        for field, allowed_fields in nested_fields.items():
            entries = row.content[field]
            if not isinstance(entries, list) or any(
                not isinstance(entry, dict) or set(entry) != allowed_fields
                for entry in entries
            ):
                raise ValueError("Stored recommendation entries are malformed")
        content = RecommendationsResponse.model_validate(row.content)
        if (
            content.source != row.generation_source
            or content.available != (row.generation_source in {"ollama", "groq"})
        ):
            raise ValueError("Source mismatch")
        return SavedRecommendation(
            id=row.id,
            analysis_id=row.analysis_id,
            source=row.generation_source,
            model=row.model_name,
            content_version=row.content_version,
            created_at=row.created_at,
            recommendations=content,
            warnings=row.warnings,
        )
    except (TypeError, ValueError):
        raise StoredGuidanceInvalid from None


def list_recommendations(
    session: Session, *, analysis_id: UUID, owner_id: UUID, limit: int = 50
) -> list[SavedRecommendation]:
    """Read validated recommendation versions newest first for the owner."""
    _owned_analysis(session, analysis_id, owner_id)
    rows = session.scalars(
        select(Recommendation)
        .where(Recommendation.analysis_id == analysis_id, Recommendation.user_id == owner_id)
        .order_by(Recommendation.created_at.desc(), Recommendation.id.desc())
        .limit(limit)
    ).all()
    return [_recommendation_dto(row) for row in rows]


def get_recommendation(
    session: Session, *, recommendation_id: UUID, owner_id: UUID
) -> SavedRecommendation:
    row = session.scalar(
        select(Recommendation)
        .join(Analysis, Analysis.id == Recommendation.analysis_id)
        .where(
            Recommendation.id == recommendation_id,
            Recommendation.user_id == owner_id,
            Analysis.user_id == owner_id,
        )
    )
    if row is None:
        raise GuidanceNotFound
    return _recommendation_dto(row)


def delete_recommendation(
    session: Session, *, recommendation_id: UUID, owner_id: UUID
) -> bool:
    try:
        deleted_id = session.scalar(
            delete(Recommendation)
            .where(Recommendation.id == recommendation_id,
                   Recommendation.user_id == owner_id)
            .returning(Recommendation.id)
        )
        if deleted_id is None:
            return False
        session.commit()
        return True
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def create_interview_session(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
    response: InterviewResponse,
    include_answers: bool,
) -> PersistentInterviewSession:
    """Atomically save one stable question set after generation completes."""
    try:
        _owned_analysis(session, analysis_id, owner_id)
        row = InterviewSession(
            user_id=owner_id,
            analysis_id=analysis_id,
            difficulty=response.difficulty,
            question_count=response.requested_questions,
            generated_question_count=len(response.questions),
            include_answers=include_answers,
            generation_source=response.source,
            model_name=response.model[:100] if response.model else None,
            practice_status="in_progress",
            generation_time_seconds=response.generation_time_seconds,
            warnings=list(response.warnings),
            sample_answer_status=response.diagnostics.sample_answer_validation_status,
        )
        for position, question in enumerate(response.questions, start=1):
            row.questions.append(
                InterviewQuestion(
                    position=position,
                    category=question.category,
                    skill_name=question.skill,
                    skill_status=question.skill_status,
                    question_text=question.question,
                    hint=question.hint or None,
                    sample_answer=question.sample_answer if include_answers else None,
                )
            )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _interview_dto(row)
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def _interview_dto(row: InterviewSession) -> PersistentInterviewSession:
    questions: list[PersistentInterviewQuestion] = []
    for question in row.questions:
        answer = question.answer
        questions.append(PersistentInterviewQuestion(
            id=question.id,
            position=question.position,
            category=question.category,
            skill=question.skill_name,
            skill_status=question.skill_status,
            difficulty=row.difficulty,
            question=question.question_text,
            hint=question.hint,
            sample_answer=question.sample_answer,
            answer={
                "answer_text": answer.answer_text if answer else None,
                "is_practiced": answer.is_practiced if answer else False,
                "hint_viewed": answer.hint_viewed if answer else False,
                "sample_answer_viewed": answer.sample_answer_viewed if answer else False,
                "updated_at": answer.updated_at if answer else None,
            },
        ))
    next_position = next(
        (question.position for question in questions if not question.answer.is_practiced),
        max(1, len(questions)),
    )
    return PersistentInterviewSession(
        id=row.id,
        analysis_id=row.analysis_id,
        difficulty=row.difficulty,
        question_count=row.question_count,
        generated_question_count=row.generated_question_count,
        include_answers=row.include_answers,
        source=row.generation_source,
        model=row.model_name,
        status=row.practice_status,
        current_position=next_position,
        generation_time_seconds=row.generation_time_seconds,
        sample_answer_status=row.sample_answer_status,
        warnings=row.warnings,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
        questions=questions,
    )


def list_interview_sessions(
    session: Session, *, analysis_id: UUID, owner_id: UUID
) -> list[PersistentInterviewSession]:
    _owned_analysis(session, analysis_id, owner_id)
    rows = session.scalars(
        select(InterviewSession)
        .options(selectinload(InterviewSession.questions).selectinload(InterviewQuestion.answer))
        .where(InterviewSession.analysis_id == analysis_id, InterviewSession.user_id == owner_id)
        .order_by(InterviewSession.created_at.desc(), InterviewSession.id.desc())
    ).all()
    return [_interview_dto(row) for row in rows]


def get_interview_session(
    session: Session, *, session_id: UUID, owner_id: UUID
) -> PersistentInterviewSession:
    row = session.scalar(
        select(InterviewSession)
        .options(selectinload(InterviewSession.questions).selectinload(InterviewQuestion.answer))
        .join(Analysis, Analysis.id == InterviewSession.analysis_id)
        .where(
            InterviewSession.id == session_id,
            InterviewSession.user_id == owner_id,
            Analysis.user_id == owner_id,
        )
    )
    if row is None:
        raise GuidanceNotFound
    return _interview_dto(row)


def update_interview_answer(
    session: Session,
    *,
    session_id: UUID,
    question_id: UUID,
    owner_id: UUID,
    update: InterviewAnswerUpdate,
) -> PersistentInterviewSession:
    """Upsert answer and practice state under one owner-scoped transaction."""
    question = session.scalar(
        select(InterviewQuestion)
        .join(InterviewSession, InterviewSession.id == InterviewQuestion.interview_session_id)
        .join(Analysis, Analysis.id == InterviewSession.analysis_id)
        .where(
            InterviewQuestion.id == question_id,
            InterviewSession.id == session_id,
            InterviewSession.user_id == owner_id,
            Analysis.user_id == owner_id,
        )
        .with_for_update(of=InterviewSession)
    )
    if question is None:
        raise GuidanceNotFound
    try:
        row = question.answer
        if row is None:
            row = InterviewAnswer(question_id=question.id)
            question.answer = row
        fields = update.model_fields_set
        for name in ("answer_text", "is_practiced", "hint_viewed", "sample_answer_viewed"):
            if name in fields:
                setattr(row, name, getattr(update, name))
        interview = question.interview_session
        interview.updated_at = datetime.now(UTC)
        session.commit()
        return get_interview_session(session, session_id=session_id, owner_id=owner_id)
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def set_interview_status(
    session: Session, *, session_id: UUID, owner_id: UUID, completed: bool
) -> PersistentInterviewSession:
    row = session.scalar(
        select(InterviewSession)
        .join(Analysis, Analysis.id == InterviewSession.analysis_id)
        .where(
            InterviewSession.id == session_id,
            InterviewSession.user_id == owner_id,
            Analysis.user_id == owner_id,
        )
        .with_for_update()
    )
    if row is None:
        raise GuidanceNotFound
    try:
        row.practice_status = "completed" if completed else "in_progress"
        row.completed_at = datetime.now(UTC) if completed else None
        row.updated_at = datetime.now(UTC)
        session.commit()
        return get_interview_session(session, session_id=session_id, owner_id=owner_id)
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def delete_interview_session(session: Session, *, session_id: UUID, owner_id: UUID) -> bool:
    try:
        deleted_id = session.scalar(
            delete(InterviewSession)
            .where(InterviewSession.id == session_id,
                   InterviewSession.user_id == owner_id)
            .returning(InterviewSession.id)
        )
        if deleted_id is None:
            return False
        session.commit()
        return True
    except SQLAlchemyError:
        session.rollback()
        raise GuidanceUnavailable from None


def get_recent_preparation(session: Session, *, owner_id: UUID) -> RecentPreparation:
    """Fetch dashboard guidance and resumable sessions without per-analysis calls."""
    recommendations = session.scalars(
        select(Recommendation)
        .where(Recommendation.user_id == owner_id)
        .order_by(Recommendation.created_at.desc(), Recommendation.id.desc())
        .limit(5)
    ).all()
    interviews = session.scalars(
        select(InterviewSession)
        .options(selectinload(InterviewSession.questions).selectinload(InterviewQuestion.answer))
        .where(InterviewSession.user_id == owner_id, InterviewSession.practice_status == "in_progress")
        .order_by(InterviewSession.updated_at.desc(), InterviewSession.id.desc())
        .limit(5)
    ).all()
    recent_interviews = session.scalars(
        select(InterviewSession)
        .options(selectinload(InterviewSession.questions).selectinload(InterviewQuestion.answer))
        .where(InterviewSession.user_id == owner_id)
        .order_by(InterviewSession.created_at.desc(), InterviewSession.id.desc())
        .limit(5)
    ).all()
    return RecentPreparation(
        recent_recommendations=[_recommendation_dto(row) for row in recommendations],
        incomplete_interviews=[_interview_dto(row) for row in interviews],
        recent_interviews=[_interview_dto(row) for row in recent_interviews],
    )

