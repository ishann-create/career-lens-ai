"""Owner-scoped persistence API for saved recommendations and interview practice."""

from types import SimpleNamespace
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai.generation_provider import configured_provider
from app.models import User
from app.schemas.analysis_history import SavedAnalysisDetail
from app.schemas.persistent_guidance import (
    InterviewAnswerUpdate,
    InterviewGenerationInput,
    RecommendationGenerationInput,
    PersistentInterviewSession,
    PersistentInterviewSessionList,
    RecentPreparation,
    RecommendationVersionList,
    SavedRecommendation,
)
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.dependencies import get_authenticated_db, get_current_user
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)
from app.services.interview_service import generate_interview_questions
from app.services.persistent_guidance_service import (
    GuidanceNotFound,
    GuidanceUnavailable,
    StoredGuidanceInvalid,
    create_interview_session,
    delete_interview_session,
    delete_recommendation,
    get_interview_session,
    get_recent_preparation,
    get_recommendation,
    list_interview_sessions,
    list_recommendations,
    save_recommendation,
    set_interview_status,
    update_interview_answer,
)
from app.services.recommendation_service import generate_recommendations
from app.services.saved_analysis_service import (
    SavedAnalysisNotFound,
    SavedAnalysisUnavailable,
    get_saved_analysis_detail,
)


router = APIRouter(tags=["saved preparation"])
_COMMON_LIMITS = [
    Depends(rate_limit_ip("read_ip")),
    Depends(rate_limit_authenticated_user("read_ip")),
]


@router.get(
    "/api/v1/preparation/recent",
    response_model=RecentPreparation,
    dependencies=_COMMON_LIMITS,
)
def read_recent_preparation(
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> RecentPreparation:
    """Return a compact, owner-scoped dashboard preparation summary."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_recent_preparation(session, owner_id=current_user.id)
    except StoredGuidanceInvalid:
        raise HTTPException(status_code=500, detail="Saved preparation is unavailable.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


def _analysis_input(detail: SavedAnalysisDetail) -> tuple[SimpleNamespace, dict]:
    """Adapt validated stored fields to existing service interfaces."""
    match = SimpleNamespace(
        job_title=detail.job_title,
        overall_score=detail.overall_score,
        score_status=detail.score_status,
        matched_required_skills=detail.matched_required_skills,
        missing_required_skills=detail.missing_required_skills,
        matched_preferred_skills=detail.matched_preferred_skills,
        missing_preferred_skills=detail.missing_preferred_skills,
        matched_unclassified_skills=detail.matched_unclassified_skills,
        unclassified_skills=detail.unclassified_skills,
    )
    return match, detail.skill_gap_analysis.model_dump(mode="python")


def _load_owned_snapshot(session: Session, analysis_id: UUID, owner_id: UUID) -> SavedAnalysisDetail:
    try:
        return get_saved_analysis_detail(
            session, analysis_id=analysis_id, owner_id=owner_id
        )
    except SQLAlchemyError:
        try:
            session.rollback()
        except Exception:
            pass
        raise HTTPException(
            status_code=503,
            detail="Saved preparation is temporarily unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from None
    except SavedAnalysisNotFound:
        raise HTTPException(
            status_code=404, detail="Saved analysis not found.",
            headers={"Cache-Control": "no-store"},
        ) from None
    except SavedAnalysisUnavailable:
        raise HTTPException(
            status_code=409, detail="Saved analysis cannot support this operation.",
            headers={"Cache-Control": "no-store"},
        ) from None


def _db_unavailable(session: Session) -> HTTPException:
    try:
        session.rollback()
    except Exception:
        pass
    return HTTPException(
        status_code=503,
        detail="Saved preparation is temporarily unavailable.",
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/api/v1/analyses/{analysis_id}/recommendations",
    response_model=SavedRecommendation,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS,
                  Depends(rate_limit_ip("recommendation_ip")),
                  Depends(rate_limit_authenticated_user("recommendation_ip"))],
)
async def generate_saved_recommendations(
    analysis_id: UUID,
    response: Response,
    data: RecommendationGenerationInput = RecommendationGenerationInput(),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> SavedRecommendation:
    """Generate from trusted stored scores and persist a new immutable version."""
    response.headers["Cache-Control"] = "no-store"
    detail = _load_owned_snapshot(session, analysis_id, current_user.id)
    match, gaps = _analysis_input(detail)
    session.rollback()  # Do not keep a database transaction open during local inference.
    if data.external_ai_consent:
        generated = await run_in_threadpool(
            generate_recommendations, match, gaps, external_ai_consent=True
        )
    else:
        generated = await run_in_threadpool(generate_recommendations, match, gaps)
    recommendation_warnings = list(detail.warnings)
    if not generated.available:
        fallback_notices = {
            "fallback_rate_limited": "Groq is rate limited; deterministic recommendations are shown. Try again after the provider cooldown.",
            "fallback_timeout": "Groq generation timed out; deterministic recommendations are shown.",
            "fallback_connection_failure": "Groq could not be reached; deterministic recommendations are shown.",
        }
        recommendation_warnings.append(fallback_notices.get(
            generated.validation_status,
            "Groq is selected but external AI consent was not provided; deterministic recommendations are shown."
            if configured_provider() == "groq" and not data.external_ai_consent
            else "Deterministic recommendations are shown because AI generation was unavailable, not selected, or failed validation.",
        ))
    try:
        return await run_in_threadpool(
            save_recommendation,
            session,
            analysis_id=analysis_id,
            owner_id=current_user.id,
            response=generated,
            warnings=recommendation_warnings,
        )
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Saved analysis not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except (GuidanceUnavailable, SQLAlchemyError):
        raise _db_unavailable(session) from None


@router.get(
    "/api/v1/analyses/{analysis_id}/recommendations",
    response_model=RecommendationVersionList,
    dependencies=_COMMON_LIMITS,
)
def read_saved_recommendations(
    analysis_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> RecommendationVersionList:
    response.headers["Cache-Control"] = "no-store"
    try:
        return RecommendationVersionList(items=list_recommendations(
            session, analysis_id=analysis_id, owner_id=current_user.id
        ))
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Saved analysis not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except StoredGuidanceInvalid:
        raise HTTPException(status_code=500, detail="Saved recommendations are unavailable.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.get(
    "/api/v1/recommendations/{recommendation_id}",
    response_model=SavedRecommendation,
    dependencies=_COMMON_LIMITS,
)
def read_recommendation_version(
    recommendation_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> SavedRecommendation:
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_recommendation(session, recommendation_id=recommendation_id,
                                  owner_id=current_user.id)
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Saved recommendation not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except StoredGuidanceInvalid:
        raise HTTPException(status_code=500, detail="Saved recommendations are unavailable.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.delete(
    "/api/v1/recommendations/{recommendation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS],
)
def remove_recommendation_version(
    recommendation_id: UUID,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> Response:
    try:
        deleted = delete_recommendation(session, recommendation_id=recommendation_id,
                                        owner_id=current_user.id)
    except GuidanceUnavailable:
        raise _db_unavailable(session) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Saved recommendation not found.",
                            headers={"Cache-Control": "no-store"})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post(
    "/api/v1/analyses/{analysis_id}/interview-sessions",
    response_model=PersistentInterviewSession,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS,
                  Depends(rate_limit_ip("interview_ip")),
                  Depends(rate_limit_authenticated_user("interview_ip"))],
)
async def create_saved_interview(
    analysis_id: UUID,
    data: InterviewGenerationInput,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSession:
    """Generate questions from saved analysis evidence and persist one session."""
    response.headers["Cache-Control"] = "no-store"
    detail = _load_owned_snapshot(session, analysis_id, current_user.id)
    match, gaps = _analysis_input(detail)
    session.rollback()
    if data.external_ai_consent:
        generated = await run_in_threadpool(
            generate_interview_questions,
            match, data.difficulty, data.question_count, data.include_answers, None, gaps,
            external_ai_consent=True,
        )
    else:
        generated = await run_in_threadpool(
            generate_interview_questions,
            match, data.difficulty, data.question_count, data.include_answers, None, gaps,
        )
    try:
        return await run_in_threadpool(
            create_interview_session,
            session,
            analysis_id=analysis_id,
            owner_id=current_user.id,
            response=generated,
            include_answers=data.include_answers,
        )
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Saved analysis not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except (GuidanceUnavailable, SQLAlchemyError):
        raise _db_unavailable(session) from None


@router.get(
    "/api/v1/analyses/{analysis_id}/interview-sessions",
    response_model=PersistentInterviewSessionList,
    dependencies=_COMMON_LIMITS,
)
def read_saved_interviews(
    analysis_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSessionList:
    response.headers["Cache-Control"] = "no-store"
    try:
        return PersistentInterviewSessionList(items=list_interview_sessions(
            session, analysis_id=analysis_id, owner_id=current_user.id
        ))
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Saved analysis not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.get(
    "/api/v1/interview-sessions/{session_id}",
    response_model=PersistentInterviewSession,
    dependencies=_COMMON_LIMITS,
)
def read_interview(
    session_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSession:
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_interview_session(session, session_id=session_id, owner_id=current_user.id)
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Interview session not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.patch(
    "/api/v1/interview-sessions/{session_id}/questions/{question_id}",
    response_model=PersistentInterviewSession,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS],
)
def save_interview_answer(
    session_id: UUID,
    question_id: UUID,
    data: InterviewAnswerUpdate,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSession:
    response.headers["Cache-Control"] = "no-store"
    try:
        return update_interview_answer(session, session_id=session_id,
                                       question_id=question_id, owner_id=current_user.id,
                                       update=data)
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Interview session not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.post(
    "/api/v1/interview-sessions/{session_id}/complete",
    response_model=PersistentInterviewSession,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS],
)
def complete_interview(
    session_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSession:
    response.headers["Cache-Control"] = "no-store"
    try:
        return set_interview_status(session, session_id=session_id,
                                    owner_id=current_user.id, completed=True)
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Interview session not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.post(
    "/api/v1/interview-sessions/{session_id}/resume",
    response_model=PersistentInterviewSession,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS],
)
def resume_interview(
    session_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> PersistentInterviewSession:
    response.headers["Cache-Control"] = "no-store"
    try:
        return set_interview_status(session, session_id=session_id,
                                    owner_id=current_user.id, completed=False)
    except GuidanceNotFound:
        raise HTTPException(status_code=404, detail="Interview session not found.",
                            headers={"Cache-Control": "no-store"}) from None
    except SQLAlchemyError:
        raise _db_unavailable(session) from None


@router.delete(
    "/api/v1/interview-sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_authenticated_csrf), *_COMMON_LIMITS],
)
def remove_interview(
    session_id: UUID,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> Response:
    try:
        deleted = delete_interview_session(session, session_id=session_id,
                                           owner_id=current_user.id)
    except GuidanceUnavailable:
        raise _db_unavailable(session) from None
    if not deleted:
        raise HTTPException(status_code=404, detail="Interview session not found.",
                            headers={"Cache-Control": "no-store"})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})

