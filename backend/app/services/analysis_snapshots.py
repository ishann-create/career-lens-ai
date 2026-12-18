"""Build versioned, privacy-limited persistence data from trusted match output."""

from pydantic import ValidationError

from app.repositories.analysis_types import (
    AnalysisCreateData,
    AnalysisEmbeddingMetadata,
    AnalysisExperienceMetadata,
    AnalysisMetadata,
    AnalysisScoreDetails,
    AnalysisSkillSnapshot,
)
from app.schemas.match import MatchResponse


SNAPSHOT_VERSION = 1


class InvalidAnalysisSnapshot(ValueError):
    """Raised when trusted match output cannot form a supported snapshot."""


def build_analysis_create_data(match_report: MatchResponse) -> AnalysisCreateData:
    """Map only approved match-report fields into the version-one DB snapshot.

    The uploaded filename is intentionally dropped. This function does not
    serialize the whole MatchResponse, so future response fields are not
    persisted unless explicitly added here.
    """
    if not isinstance(match_report, MatchResponse):
        raise InvalidAnalysisSnapshot("A validated server match report is required.")

    try:
        report = match_report
        skill_snapshot = AnalysisSkillSnapshot(
            candidate_skills=list(report.candidate_skills),
            required_skills=list(report.required_skills),
            preferred_skills=list(report.preferred_skills),
            unclassified_skills=list(report.unclassified_skills),
            matched_required_skills=list(report.matched_required_skills),
            missing_required_skills=list(report.missing_required_skills),
            matched_preferred_skills=list(report.matched_preferred_skills),
            missing_preferred_skills=list(report.missing_preferred_skills),
            matched_unclassified_skills=list(report.matched_unclassified_skills),
            missing_unclassified_skills=list(report.missing_unclassified_skills),
            additional_candidate_skills=list(report.additional_candidate_skills),
            total_matched_unique_skills=report.total_matched_unique_skills,
            skill_gap_analysis=report.skill_gap_analysis.model_dump(mode="python"),
        )
        return AnalysisCreateData(
            target_job_title=report.job_title,
            overall_score=report.overall_score,
            score_status=report.score_status,
            required_skill_coverage=report.required_skill_coverage,
            preferred_skill_coverage=report.preferred_skill_coverage,
            semantic_similarity=report.semantic_similarity,
            semantic_component=report.semantic_component,
            scoring_version=report.scoring_version,
            snapshot_version=SNAPSHOT_VERSION,
            skill_snapshot=skill_snapshot,
            score_details=AnalysisScoreDetails(
                effective_weights=dict(report.effective_weights),
                weighted_contributions=dict(report.weighted_contributions),
            ),
            analysis_metadata=AnalysisMetadata(
                experience=AnalysisExperienceMetadata(
                    required_min_years=report.experience.required_min_years,
                    required_max_years=report.experience.required_max_years,
                    evaluated=report.experience.evaluated,
                ),
                embedding=AnalysisEmbeddingMetadata(
                    model_name=report.embedding.model_name,
                    dimension=report.embedding.dimension,
                    resume_chunks=report.embedding.resume_chunks,
                    job_chunks=report.embedding.job_chunks,
                    available=report.embedding.available,
                ),
                warnings=list(report.warnings),
                disclaimer=report.disclaimer,
            ),
        )
    except (AttributeError, TypeError, ValueError, ValidationError):
        raise InvalidAnalysisSnapshot(
            "The match report does not satisfy the saved snapshot contract."
        ) from None
