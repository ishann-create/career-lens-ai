"""Validated internal values accepted by the analysis repositories.

These models are repository inputs, not public request bodies. API services
must build them from server-computed analysis results rather than browser JSON.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.skill_gap import SkillGapAnalysis


class ResumeMetadataInput(BaseModel):
    """Minimal metadata permitted for an uploaded resume record."""

    model_config = ConfigDict(extra="forbid")

    file_type: Literal["pdf", "docx"]
    file_size_bytes: int = Field(ge=1, le=5 * 1024 * 1024)
    page_count: int | None = Field(default=None, gt=0)
    word_count: int = Field(ge=0)


class AnalysisSkillSnapshot(BaseModel):
    """Version-one skill data needed to render a historical match report."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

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
    total_matched_unique_skills: int = Field(ge=0)
    skill_gap_analysis: SkillGapAnalysis

    @field_validator("skill_gap_analysis")
    @classmethod
    def validate_gap_coverage(cls, value: SkillGapAnalysis) -> SkillGapAnalysis:
        """Keep nested coverage numbers finite and within their percentage range."""
        for category in value.category_analysis.values():
            coverage = category.coverage_percentage
            if coverage is not None and (
                not math.isfinite(coverage) or not 0 <= coverage <= 100
            ):
                raise ValueError("category coverage must be between 0 and 100.")
        return value


class AnalysisScoreDetails(BaseModel):
    """Validated scoring weights and contributions, without duplicate scores."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    effective_weights: dict[str, float]
    weighted_contributions: dict[str, float]

    @field_validator("effective_weights")
    @classmethod
    def validate_weight_components(cls, values: dict[str, float]) -> dict[str, float]:
        if not set(values).issubset({"required", "preferred", "semantic"}):
            raise ValueError("Unknown scoring component.")
        if any(not 0 <= value <= 1 for value in values.values()):
            raise ValueError("Effective weights must be between 0 and 1.")
        return values

    @field_validator("weighted_contributions")
    @classmethod
    def validate_contribution_components(
        cls, values: dict[str, float]
    ) -> dict[str, float]:
        if not set(values).issubset({"required", "preferred", "semantic"}):
            raise ValueError("Unknown scoring component.")
        if any(not 0 <= value <= 100 for value in values.values()):
            raise ValueError("Weighted contributions must be between 0 and 100.")
        return values


class AnalysisExperienceMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    required_min_years: float | None
    required_max_years: float | None
    evaluated: bool


class AnalysisEmbeddingMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str
    dimension: int | None = Field(default=None, ge=1)
    resume_chunks: int | None = Field(default=None, ge=0)
    job_chunks: int | None = Field(default=None, ge=0)
    available: bool


class AnalysisMetadata(BaseModel):
    """Safe display metadata; excludes vectors, source text and prompts."""

    model_config = ConfigDict(extra="forbid")

    experience: AnalysisExperienceMetadata
    embedding: AnalysisEmbeddingMetadata
    warnings: list[str]
    disclaimer: str


class AnalysisCreateData(BaseModel):
    """Validated server-computed analysis fields for persistence."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    target_job_title: str | None = Field(default=None, max_length=200)
    overall_score: float | None = Field(default=None, ge=0, le=100)
    score_status: Literal[
        "complete", "partial", "insufficient_requirements", "unavailable"
    ]
    required_skill_coverage: float | None = Field(default=None, ge=0, le=100)
    preferred_skill_coverage: float | None = Field(default=None, ge=0, le=100)
    semantic_similarity: float | None = Field(default=None, ge=-1, le=1)
    semantic_component: float | None = Field(default=None, ge=0, le=100)
    scoring_version: str = Field(min_length=1, max_length=32)
    snapshot_version: int = Field(default=1, gt=0, le=32767)
    skill_snapshot: AnalysisSkillSnapshot
    score_details: AnalysisScoreDetails
    analysis_metadata: AnalysisMetadata
