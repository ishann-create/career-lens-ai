"""Pydantic response models for structured skill gap analysis."""
from pydantic import BaseModel

class SkillGapSummary(BaseModel):
    total_required_skills: int
    matched_required_count: int
    missing_required_count: int
    total_preferred_skills: int
    matched_preferred_count: int
    missing_preferred_count: int
    unclassified_gap_count: int
    total_unique_missing_skills: int
    relevant_strengths_count: int
    additional_skills_count: int

class SkillGapItem(BaseModel):
    skill: str
    category: str
    priority: str
    requirement_type: str
    reason: str
    suggested_foundations: list[str]
    foundations_already_detected: list[str]
    foundations_not_detected: list[str]

class CategoryGap(BaseModel):
    total_job_skills: int
    matched_skills: list[str]
    missing_skills: list[str]
    coverage_percentage: float | None

class SkillGapAnalysis(BaseModel):
    summary: SkillGapSummary
    high_priority: list[SkillGapItem]
    medium_priority: list[SkillGapItem]
    review_priority: list[SkillGapItem]
    relevant_strengths: list[str]
    additional_skills: list[str]
    category_analysis: dict[str, CategoryGap]
    suggested_learning_order: list[str]
    limitations: list[str]
