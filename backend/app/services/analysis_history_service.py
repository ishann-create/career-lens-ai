"""Build compact, paginated history from owner-scoped repository queries."""

from math import ceil
from uuid import UUID

from sqlalchemy.orm import Session

from app.repositories.analyses import (
    count_analyses_for_owner,
    list_analysis_page_for_owner,
)
from app.schemas.analysis_history import AnalysisHistoryItem, AnalysisHistoryPage


def get_analysis_history(
    session: Session,
    *,
    owner_id: UUID,
    page: int = 1,
    page_size: int = 10,
) -> AnalysisHistoryPage:
    """Fetch a page and owner-specific count without loading JSON snapshots."""
    if isinstance(page, bool) or not isinstance(page, int) or page < 1:
        raise ValueError("page must be a positive integer.")
    if (
        isinstance(page_size, bool)
        or not isinstance(page_size, int)
        or not 1 <= page_size <= 50
    ):
        raise ValueError("page_size must be between 1 and 50.")

    total_items = count_analyses_for_owner(session, owner_id=owner_id)
    total_pages = ceil(total_items / page_size) if total_items else 0
    # Avoid issuing an enormous OFFSET for out-of-range (or extremely large)
    # page numbers. The count is still owner-scoped and the result is known to
    # be empty once the requested starting row is beyond that count.
    if (page - 1) * page_size >= total_items:
        summaries = []
    else:
        summaries = list_analysis_page_for_owner(
            session,
            owner_id=owner_id,
            page=page,
            page_size=page_size,
        )
    return AnalysisHistoryPage(
        items=[
            AnalysisHistoryItem(
                id=row.id,
                job_title=row.target_job_title,
                overall_match_score=row.overall_score,
                required_skill_coverage=row.required_skill_coverage,
                preferred_skill_coverage=row.preferred_skill_coverage,
                created_at=row.created_at,
            )
            for row in summaries
        ],
        page=page,
        page_size=page_size,
        total_items=total_items,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_previous=page > 1,
    )
