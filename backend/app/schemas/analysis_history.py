"""Safe public response schemas for saved analysis history."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.match import EmbeddingMetadata, ExperienceMatch
from app.schemas.skill_gap import SkillGapAnalysis


class AnalysisHistoryItem(BaseModel):
    """A compact report summary; snapshot and user data stay private."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    job_title: str | None
    overall_match_score: float | None
    required_skill_coverage: float | None
    preferred_skill_coverage: float | None
    created_at: datetime


class AnalysisHistoryPage(BaseModel):
    """Page metadata and the safe summaries on the requested page."""

    model_config = ConfigDict(extra="forbid")

    items: list[AnalysisHistoryItem]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=50)
    total_items: int = Field(ge=0)
    total_pages: int = Field(ge=0)
    has_next: bool
    has_previous: bool


class SavedAnalysisDetail(BaseModel):
    """Explicit allowlist for rendering one immutable saved match report.

    The original filename is intentionally absent: the persistence layer does
    not retain it. The remaining matching fields mirror the existing result
    contract so a future frontend adapter can reuse its result components.
    """

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    id: UUID
    created_at: datetime
    job_title: str | None
    overall_score: float | None
    score_status: Literal[
        "complete", "partial", "insufficient_requirements", "unavailable"
    ]
    scoring_version: str
    snapshot_version: int = Field(gt=0)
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
    required_skill_coverage: float | None = Field(default=None, ge=0, le=100)
    preferred_skill_coverage: float | None = Field(default=None, ge=0, le=100)
    semantic_similarity: float | None = Field(default=None, ge=-1, le=1)
    semantic_component: float | None = Field(default=None, ge=0, le=100)
    effective_weights: dict[str, float]
    weighted_contributions: dict[str, float]
    experience: ExperienceMatch
    embedding: EmbeddingMetadata
    warnings: list[str]
    disclaimer: str
    skill_gap_analysis: SkillGapAnalysis
