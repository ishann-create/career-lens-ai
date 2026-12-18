"""Ownership-scoped repository operations for saved match analyses."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.models import Analysis
from app.repositories.analysis_types import AnalysisCreateData


DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 50
MAX_OFFSET = 10_000


@dataclass(frozen=True)
class AnalysisSummary:
    """Small history-list row that does not load JSONB snapshots."""

    id: UUID
    user_id: UUID
    resume_id: UUID
    target_job_title: str | None
    overall_score: float | None
    required_skill_coverage: float | None
    preferred_skill_coverage: float | None
    score_status: str
    scoring_version: str
    created_at: datetime


@dataclass(frozen=True)
class AnalysisHistorySummary:
    """Public-list projection without owner, resume, or snapshot fields."""

    id: UUID
    target_job_title: str | None
    overall_score: float | None
    required_skill_coverage: float | None
    preferred_skill_coverage: float | None
    created_at: datetime


def _validate_owner_id(owner_id: UUID) -> None:
    if not isinstance(owner_id, UUID):
        raise TypeError("owner_id must be a UUID.")


def _validate_pagination(limit: int, offset: int) -> None:
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("limit must be an integer.")
    if not 1 <= limit <= MAX_PAGE_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_SIZE}.")
    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or not 0 <= offset <= MAX_OFFSET
    ):
        raise ValueError(f"offset must be between 0 and {MAX_OFFSET}.")


def create_analysis(
    session: Session,
    *,
    owner_id: UUID,
    resume_id: UUID,
    data: AnalysisCreateData,
) -> Analysis:
    """Add a validated server-computed snapshot and flush generated fields.

    The service layer must construct ``data`` from trusted backend results.
    This method never accepts raw JSON or commits the transaction, allowing a
    service to save Resume metadata and Analysis together atomically.
    """
    _validate_owner_id(owner_id)
    if not isinstance(resume_id, UUID):
        raise TypeError("resume_id must be a UUID.")
    if not isinstance(data, AnalysisCreateData):
        raise TypeError("data must be validated AnalysisCreateData.")

    # Revalidate a detached copy so later mutation cannot bypass validation.
    validated = AnalysisCreateData.model_validate(data.model_dump(mode="python"))
    analysis = Analysis(
        user_id=owner_id,
        resume_id=resume_id,
        target_job_title=validated.target_job_title,
        overall_score=validated.overall_score,
        score_status=validated.score_status,
        required_skill_coverage=validated.required_skill_coverage,
        preferred_skill_coverage=validated.preferred_skill_coverage,
        semantic_similarity=validated.semantic_similarity,
        semantic_component=validated.semantic_component,
        scoring_version=validated.scoring_version,
        snapshot_version=validated.snapshot_version,
        skill_snapshot=validated.skill_snapshot.model_dump(mode="json"),
        score_details=validated.score_details.model_dump(mode="json"),
        analysis_metadata=validated.analysis_metadata.model_dump(mode="json"),
    )
    session.add(analysis)
    session.flush()
    return analysis


def get_analysis_for_owner(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
) -> Analysis | None:
    """Return a full analysis only when both ID and owner match."""
    if not isinstance(analysis_id, UUID):
        raise TypeError("analysis_id must be a UUID.")
    _validate_owner_id(owner_id)
    statement = select(Analysis).where(
        Analysis.id == analysis_id,
        Analysis.user_id == owner_id,
    )
    return session.scalar(statement)


def list_analyses_for_owner(
    session: Session,
    *,
    owner_id: UUID,
    limit: int = DEFAULT_PAGE_SIZE,
    offset: int = 0,
    before_created_at: datetime | None = None,
    before_analysis_id: UUID | None = None,
) -> list[AnalysisSummary]:
    """List compact owner-scoped summaries in stable newest-first order.

    The optional timestamp/ID cursor supports the keyset API designed for
    history. Offset remains available for bounded internal/test use; callers
    must not combine a cursor with a non-zero offset.
    """
    _validate_owner_id(owner_id)
    _validate_pagination(limit, offset)
    if (before_created_at is None) != (before_analysis_id is None):
        raise ValueError("Both cursor values must be supplied together.")
    if before_created_at is not None:
        if (
            before_created_at.tzinfo is None
            or before_created_at.utcoffset() is None
        ):
            raise ValueError("before_created_at must be timezone-aware.")
        if not isinstance(before_analysis_id, UUID):
            raise TypeError("before_analysis_id must be a UUID.")
        if offset != 0:
            raise ValueError("offset cannot be combined with a keyset cursor.")

    statement = select(
        Analysis.id,
        Analysis.user_id,
        Analysis.resume_id,
        Analysis.target_job_title,
        Analysis.overall_score,
        Analysis.required_skill_coverage,
        Analysis.preferred_skill_coverage,
        Analysis.score_status,
        Analysis.scoring_version,
        Analysis.created_at,
    ).where(Analysis.user_id == owner_id)
    if before_created_at is not None and before_analysis_id is not None:
        statement = statement.where(
            or_(
                Analysis.created_at < before_created_at,
                and_(
                    Analysis.created_at == before_created_at,
                    Analysis.id < before_analysis_id,
                ),
            )
        )
    statement = (
        statement.order_by(Analysis.created_at.desc(), Analysis.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = session.execute(statement).all()
    return [AnalysisSummary(**row._mapping) for row in rows]


def list_analysis_page_for_owner(
    session: Session,
    *,
    owner_id: UUID,
    page: int,
    page_size: int,
) -> list[AnalysisHistorySummary]:
    """Return one database-paginated, owner-scoped history page.

    Public page numbers are not subject to the bounded offset used by the
    older internal ``list_analyses_for_owner`` helper. This lets an out-of-
    range page return an empty list while the API still reports the owner’s
    total count accurately.
    """
    _validate_owner_id(owner_id)
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("page must be a positive integer.")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 1 <= page_size <= MAX_PAGE_SIZE
    ):
        raise ValueError(f"page_size must be between 1 and {MAX_PAGE_SIZE}.")

    statement = (
        select(
            Analysis.id,
            Analysis.target_job_title,
            Analysis.overall_score,
            Analysis.required_skill_coverage,
            Analysis.preferred_skill_coverage,
            Analysis.created_at,
        )
        .where(Analysis.user_id == owner_id)
        .order_by(Analysis.created_at.desc(), Analysis.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    rows = session.execute(statement).all()
    return [AnalysisHistorySummary(**row._mapping) for row in rows]


def count_analyses_for_owner(session: Session, *, owner_id: UUID) -> int:
    """Count only the authenticated owner's analysis rows."""
    _validate_owner_id(owner_id)
    statement = (
        select(func.count())
        .select_from(Analysis)
        .where(Analysis.user_id == owner_id)
    )
    return int(session.scalar(statement) or 0)


def delete_analysis_for_owner(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
) -> bool:
    """Delete one owned analysis and rely on its documented DB cascades.

    A missing or foreign-owned analysis returns ``False``. The resume row is
    intentionally retained; orphan cleanup is a separate product decision.
    The caller owns commit/rollback. Database errors propagate to the service.
    """
    if not isinstance(analysis_id, UUID):
        raise TypeError("analysis_id must be a UUID.")
    _validate_owner_id(owner_id)
    statement = (
        delete(Analysis)
        .where(Analysis.id == analysis_id, Analysis.user_id == owner_id)
        .returning(Analysis.id)
    )
    return session.scalar(statement) is not None
