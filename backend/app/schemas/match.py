"""Public response model for resume-job matching."""
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from app.schemas.skill_gap import SkillGapAnalysis

class ExperienceMatch(BaseModel):
    required_min_years: float | None
    required_max_years: float | None
    evaluated: bool = False

class EmbeddingMetadata(BaseModel):
    model_name: str
    dimension: int | None
    resume_chunks: int | None
    job_chunks: int | None
    available: bool


class SavedAnalysisMetadata(BaseModel):
    """Identifiers returned only when an analysis was explicitly saved."""

    id: UUID
    created_at: datetime

class MatchResponse(BaseModel):
    filename: str
    job_title: str | None
    overall_score: float | None
    score_status: str
    scoring_version: str
    candidate_skills: list[str]
    required_skills: list[str]
    preferred_skills: list[str]
    unclassified_skills: list[str]
    matched_required_skills: list[str]
    missing_required_skills: list[str]
    matched_preferred_skills: list[str]
    missing_preferred_skills: list[str]
    matched_unclassified_skills: list[str]
    missing_unclassified_skills: list[str]
    additional_candidate_skills: list[str]
    total_matched_unique_skills: int
    required_skill_coverage: float | None
    preferred_skill_coverage: float | None
    semantic_similarity: float | None
    semantic_component: float | None
    effective_weights: dict[str, float]
    weighted_contributions: dict[str, float]
    experience: ExperienceMatch
    embedding: EmbeddingMetadata
    warnings: list[str]
    disclaimer: str
    skill_gap_analysis: SkillGapAnalysis


class MatchAnalysisResponse(MatchResponse):
    """Match response with optional persistence metadata for the analyze API."""

    saved_analysis: SavedAnalysisMetadata | None = None

