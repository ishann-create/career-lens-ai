"""Transactional deletion of one owner's saved analysis snapshot."""

from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.repositories.analyses import delete_analysis_for_owner


class AnalysisDeletionUnavailable(RuntimeError):
    """Raised when the analysis deletion transaction cannot complete."""


def delete_saved_analysis(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
) -> bool:
    """Delete one owned analysis and commit its database cascades atomically.

    Resume metadata is deliberately retained. Deleting a Resume would cascade
    to every analysis that references it, including unrelated saved reports.
    The caller's request session is reused so authentication and deletion share
    one transaction boundary.
    """
    try:
        deleted = delete_analysis_for_owner(
            session,
            analysis_id=analysis_id,
            owner_id=owner_id,
        )
        if not deleted:
            return False
        session.commit()
        return True
    except SQLAlchemyError:
        try:
            session.rollback()
        except Exception:
            # The request still receives a sanitized failure; session cleanup
            # will close the underlying connection when the dependency exits.
            pass
        raise AnalysisDeletionUnavailable(
            "The saved analysis could not be deleted."
        ) from None
