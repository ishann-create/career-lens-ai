"""Bounded response models for generated career recommendations."""

from typing import Literal

from pydantic import BaseModel, Field


class ResumeImprovement(BaseModel):
    suggestion: str = Field(max_length=180)
    rationale: str = Field(max_length=160)


class LearningSuggestion(BaseModel):
    skill: str = Field(max_length=80)
    action: str = Field(max_length=180)


class ProjectIdea(BaseModel):
    title: str = Field(max_length=100)
    description: str = Field(max_length=220)
    skills: list[str] = Field(max_length=4)


class GeneratedRecommendation(BaseModel):
    career_assessment: str = Field(max_length=280)
    resume_improvements: list[ResumeImprovement] = Field(min_length=2, max_length=4)
    learning_suggestions: list[LearningSuggestion] = Field(max_length=4)
    project_ideas: list[ProjectIdea] = Field(min_length=1, max_length=2)


class LearningRoadmapItem(BaseModel):
    skill: str
    priority: Literal["high", "medium"]
    requirement_type: Literal["required", "preferred"]
    reason: str
    suggested_foundations: list[str]
    action: str


class RecommendationsResponse(BaseModel):
    available: bool
    source: Literal["ollama", "groq", "rule_based_fallback"]
    model: str
    career_assessment: str
    resume_improvements: list[ResumeImprovement]
    learning_roadmap: list[LearningRoadmapItem]
    project_ideas: list[ProjectIdea]
    generation_time_seconds: float | None
    validation_status: str


class RecommendationAnalysisResponse(BaseModel):
    match_report: "MatchResponse"
    recommendations: RecommendationsResponse
    warnings: list[str] = Field(default_factory=list)


from app.schemas.match import MatchResponse  # noqa: E402

RecommendationAnalysisResponse.model_rebuild()


class OllamaHealthResponse(BaseModel):
    provider: Literal["ollama", "groq", "rule_based"] = "ollama"
    available: bool
    configured_model: str
    model_available: bool
    ready: bool
