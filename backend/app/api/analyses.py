"""Authenticated endpoints for a user's saved analysis history."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.analysis_history import AnalysisHistoryPage, SavedAnalysisDetail
from app.security.dependencies import get_authenticated_db, get_current_user
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)
from app.services.analysis_history_service import get_analysis_history
from app.services.saved_analysis_service import (
    SavedAnalysisNotFound,
    SavedAnalysisUnavailable,
    get_saved_analysis_detail,
)
from app.services.analysis_deletion_service import (
    AnalysisDeletionUnavailable,
    delete_saved_analysis,
)


router = APIRouter(prefix="/api/v1/analyses", tags=["analyses"])


@router.get(
    "",
    response_model=AnalysisHistoryPage,
    dependencies=[
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
def list_analysis_history(
    response: Response,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 10,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> AnalysisHistoryPage:
    """List compact saved reports belonging to the session's active user."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_analysis_history(
            session,
            owner_id=current_user.id,
            page=page,
            page_size=page_size,
        )
    except SQLAlchemyError:
        try:
            session.rollback()
        except SQLAlchemyError:
            pass
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis history is temporarily unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from None


@router.get(
    "/{analysis_id}",
    response_model=SavedAnalysisDetail,
    dependencies=[
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
def retrieve_saved_analysis(
    analysis_id: UUID,
    response: Response,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> SavedAnalysisDetail:
    """Return one supported saved result after checking session ownership."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return get_saved_analysis_detail(
            session,
            analysis_id=analysis_id,
            owner_id=current_user.id,
        )
    except SavedAnalysisNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved analysis not found.",
            headers={"Cache-Control": "no-store"},
        ) from None
    except SavedAnalysisUnavailable:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Saved analysis is unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from None
    except SQLAlchemyError:
        try:
            session.rollback()
        except SQLAlchemyError:
            pass
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis history is temporarily unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from None


@router.delete(
    "/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
def delete_saved_analysis_route(
    analysis_id: UUID,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_authenticated_db),
) -> Response:
    """Delete one owned analysis after authenticated CSRF validation."""
    try:
        deleted = delete_saved_analysis(
            session,
            analysis_id=analysis_id,
            owner_id=current_user.id,
        )
    except AnalysisDeletionUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis deletion is temporarily unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from None

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved analysis not found.",
            headers={"Cache-Control": "no-store"},
        )
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={"Cache-Control": "no-store"},
    )
