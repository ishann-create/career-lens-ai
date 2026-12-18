"""Atomic service operation for explicitly saving trusted match results."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import DBAPIError, IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.analyses import create_analysis
from app.repositories.analysis_types import AnalysisCreateData, ResumeMetadataInput
from app.repositories.resumes import create_resume_metadata
from app.schemas.match import MatchResponse
from app.services.analysis_snapshots import (
    InvalidAnalysisSnapshot,
    build_analysis_create_data,
)


class AnalysisPersistenceError(RuntimeError):
    """Base sanitized error for saving a completed analysis."""


class InvalidPersistenceInput(AnalysisPersistenceError):
    """Raised when save inputs are invalid or the session has other writes."""


class AnalysisOwnershipError(AnalysisPersistenceError):
    """Raised when trusted owner identity is invalid for persistence."""


class AnalysisDatabaseUnavailable(AnalysisPersistenceError):
    """Raised when PostgreSQL cannot complete the save transaction."""


class AnalysisIntegrityFailure(AnalysisPersistenceError):
    """Raised when a database constraint rejects the save."""


class InvalidAnalysisSnapshotError(AnalysisPersistenceError):
    """Raised when match output cannot be represented by a supported snapshot."""


class AnalysisPersistenceFailure(AnalysisPersistenceError):
    """Raised for other sanitized persistence failures."""


@dataclass(frozen=True)
class PersistedAnalysis:
    """Detached identifiers and display metadata returned after commit."""

    analysis_id: UUID
    resume_id: UUID
    owner_id: UUID
    target_job_title: str | None
    overall_score: float | None
    score_status: str
    scoring_version: str
    snapshot_version: int
    created_at: datetime


def _validate_inputs(
    *,
    owner_id: UUID,
    resume_metadata: ResumeMetadataInput,
    match_report: MatchResponse,
) -> tuple[ResumeMetadataInput, AnalysisCreateData]:
    if not isinstance(owner_id, UUID):
        raise AnalysisOwnershipError("A trusted authenticated user is required.")
    if not isinstance(resume_metadata, ResumeMetadataInput):
        raise InvalidPersistenceInput("Validated resume metadata is required.")
    if not isinstance(match_report, MatchResponse):
        raise InvalidPersistenceInput("A validated server match report is required.")

    try:
        safe_resume_metadata = ResumeMetadataInput.model_validate(
            resume_metadata.model_dump(mode="python")
        )
    except ValidationError:
        raise InvalidPersistenceInput("Resume metadata is invalid.") from None

    try:
        analysis_data = build_analysis_create_data(match_report)
    except InvalidAnalysisSnapshot:
        raise InvalidAnalysisSnapshotError(
            "The match report cannot be saved in the supported snapshot format."
        ) from None
    return safe_resume_metadata, analysis_data


def persist_analysis(
    session: Session,
    *,
    owner_id: UUID,
    resume_metadata: ResumeMetadataInput,
    match_report: MatchResponse,
) -> PersistedAnalysis:
    """Persist minimal resume metadata and its trusted analysis atomically.

    Call at the save-request transaction boundary. Authentication may already
    have autobegun a read transaction, so this intentionally reuses that
    transaction instead of calling ``begin()``. It refuses to commit unrelated
    pending writes, then commits the two repository inserts together. The
    caller retains ownership of and closes the SQLAlchemy session.
    """
    safe_resume_metadata, analysis_data = _validate_inputs(
        owner_id=owner_id,
        resume_metadata=resume_metadata,
        match_report=match_report,
    )
    if session.new or session.dirty or session.deleted:
        raise InvalidPersistenceInput(
            "The database session contains unrelated pending changes."
        )

    try:
        resume = create_resume_metadata(
            session,
            owner_id=owner_id,
            metadata=safe_resume_metadata,
        )
        analysis = create_analysis(
            session,
            owner_id=owner_id,
            resume_id=resume.id,
            data=analysis_data,
        )
        result = PersistedAnalysis(
            analysis_id=analysis.id,
            resume_id=resume.id,
            owner_id=owner_id,
            target_job_title=analysis.target_job_title,
            overall_score=analysis.overall_score,
            score_status=analysis.score_status,
            scoring_version=analysis.scoring_version,
            snapshot_version=analysis.snapshot_version,
            created_at=analysis.created_at,
        )
        session.commit()
        return result
    except IntegrityError:
        _rollback(session)
        raise AnalysisIntegrityFailure(
            "The analysis could not be saved because it conflicts with stored data."
        ) from None
    except DBAPIError:
        _rollback(session)
        raise AnalysisDatabaseUnavailable(
            "The database is temporarily unavailable."
        ) from None
    except SQLAlchemyError:
        _rollback(session)
        raise AnalysisPersistenceFailure("The analysis could not be saved.") from None
    except Exception:
        _rollback(session)
        raise AnalysisPersistenceFailure("The analysis could not be saved.") from None


def _rollback(session: Session) -> None:
    """Roll back only the active session transaction without exposing details."""
    try:
        session.rollback()
    except Exception:
        raise AnalysisPersistenceFailure(
            "The analysis transaction could not be safely rolled back."
        ) from None
