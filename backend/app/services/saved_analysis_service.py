"""Read and validate stored analysis snapshots for one authenticated owner."""

from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.repositories.analyses import get_analysis_for_owner
from app.repositories.analysis_types import AnalysisCreateData
from app.schemas.analysis_history import SavedAnalysisDetail
from app.services.analysis_snapshots import SNAPSHOT_VERSION


SUPPORTED_SNAPSHOT_VERSION = SNAPSHOT_VERSION


class SavedAnalysisNotFound(LookupError):
    """The analysis is absent or is not owned by the requested user."""


class SavedAnalysisUnavailable(ValueError):
    """The stored report cannot be safely decoded for display."""


def get_saved_analysis_detail(
    session: Session,
    *,
    analysis_id: UUID,
    owner_id: UUID,
) -> SavedAnalysisDetail:
    """Return an allowlisted, validated snapshot without running analysis AI."""
    analysis = get_analysis_for_owner(
        session,
        analysis_id=analysis_id,
        owner_id=owner_id,
    )
    if analysis is None:
        raise SavedAnalysisNotFound("Saved analysis not found.")

    if analysis.snapshot_version != SUPPORTED_SNAPSHOT_VERSION:
        raise SavedAnalysisUnavailable("Stored analysis version is unsupported.")

    try:
        # Reuse the exact strict models used at write time. Unknown JSON keys,
        # invalid score ranges, and malformed nested skill-gap data fail closed.
        snapshot = AnalysisCreateData.model_validate(
            {
                "target_job_title": analysis.target_job_title,
                "overall_score": analysis.overall_score,
                "score_status": analysis.score_status,
                "required_skill_coverage": analysis.required_skill_coverage,
                "preferred_skill_coverage": analysis.preferred_skill_coverage,
                "semantic_similarity": analysis.semantic_similarity,
                "semantic_component": analysis.semantic_component,
                "scoring_version": analysis.scoring_version,
                "snapshot_version": analysis.snapshot_version,
                "skill_snapshot": analysis.skill_snapshot,
                "score_details": analysis.score_details,
                "analysis_metadata": analysis.analysis_metadata,
            }
        )
        return SavedAnalysisDetail(
            id=analysis.id,
            created_at=analysis.created_at,
            job_title=snapshot.target_job_title,
            overall_score=snapshot.overall_score,
            score_status=snapshot.score_status,
            scoring_version=snapshot.scoring_version,
            snapshot_version=snapshot.snapshot_version,
            candidate_skills=snapshot.skill_snapshot.candidate_skills,
            required_skills=snapshot.skill_snapshot.required_skills,
            preferred_skills=snapshot.skill_snapshot.preferred_skills,
            unclassified_skills=snapshot.skill_snapshot.unclassified_skills,
            matched_required_skills=snapshot.skill_snapshot.matched_required_skills,
            missing_required_skills=snapshot.skill_snapshot.missing_required_skills,
            matched_preferred_skills=snapshot.skill_snapshot.matched_preferred_skills,
            missing_preferred_skills=snapshot.skill_snapshot.missing_preferred_skills,
            matched_unclassified_skills=(
                snapshot.skill_snapshot.matched_unclassified_skills
            ),
            missing_unclassified_skills=(
                snapshot.skill_snapshot.missing_unclassified_skills
            ),
            additional_candidate_skills=(
                snapshot.skill_snapshot.additional_candidate_skills
            ),
            total_matched_unique_skills=(
                snapshot.skill_snapshot.total_matched_unique_skills
            ),
            required_skill_coverage=snapshot.required_skill_coverage,
            preferred_skill_coverage=snapshot.preferred_skill_coverage,
            semantic_similarity=snapshot.semantic_similarity,
            semantic_component=snapshot.semantic_component,
            effective_weights=snapshot.score_details.effective_weights,
            weighted_contributions=snapshot.score_details.weighted_contributions,
            # The storage and API models are intentionally distinct types.
            # Convert the validated storage models to plain data so Pydantic
            # can validate them as the public MatchResponse component models.
            experience=snapshot.analysis_metadata.experience.model_dump(
                mode="python"
            ),
            embedding=snapshot.analysis_metadata.embedding.model_dump(
                mode="python"
            ),
            warnings=snapshot.analysis_metadata.warnings,
            disclaimer=snapshot.analysis_metadata.disclaimer,
            skill_gap_analysis=snapshot.skill_snapshot.skill_gap_analysis,
        )
    except (ValidationError, TypeError, ValueError, AttributeError):
        raise SavedAnalysisUnavailable(
            "Stored analysis failed snapshot validation."
        ) from None
