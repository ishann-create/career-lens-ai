"""Owner-scoped persistence helpers for permitted resume metadata."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Resume
from app.repositories.analysis_types import ResumeMetadataInput


_SAFE_RESUME_LABEL = "Resume upload"


def create_resume_metadata(
    session: Session,
    *,
    owner_id: UUID,
    metadata: ResumeMetadataInput,
) -> Resume:
    """Add and flush only minimal metadata; never accept file bytes or text.

    The persisted filename is a generic label so an uploaded filename cannot
    accidentally retain a person's name or other identifying information.
    The caller owns the transaction and decides whether to commit.
    """
    if not isinstance(owner_id, UUID):
        raise TypeError("owner_id must be a UUID.")
    if not isinstance(metadata, ResumeMetadataInput):
        raise TypeError("metadata must be validated ResumeMetadataInput.")

    resume = Resume(
        user_id=owner_id,
        original_filename=_SAFE_RESUME_LABEL,
        file_type=metadata.file_type,
        file_size_bytes=metadata.file_size_bytes,
        page_count=metadata.page_count,
        word_count=metadata.word_count,
    )
    session.add(resume)
    session.flush()
    return resume


def get_resume_for_owner(
    session: Session,
    *,
    resume_id: UUID,
    owner_id: UUID,
) -> Resume | None:
    """Return a resume only when both its ID and owner match."""
    if not isinstance(resume_id, UUID) or not isinstance(owner_id, UUID):
        raise TypeError("resume_id and owner_id must be UUID values.")
    statement = select(Resume).where(
        Resume.id == resume_id,
        Resume.user_id == owner_id,
    )
    return session.scalar(statement)


def resume_is_owned_by_user(
    session: Session,
    *,
    resume_id: UUID,
    owner_id: UUID,
) -> bool:
    """Check ownership without loading metadata or exposing another owner."""
    if not isinstance(resume_id, UUID) or not isinstance(owner_id, UUID):
        raise TypeError("resume_id and owner_id must be UUID values.")
    statement = select(Resume.id).where(
        Resume.id == resume_id,
        Resume.user_id == owner_id,
    )
    return session.scalar(statement) is not None
