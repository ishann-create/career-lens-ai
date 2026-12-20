"""Public DTOs for saved recommendations and resumable interview practice."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.interview import Difficulty, QuestionCategory, SkillStatus
from app.schemas.recommendation import RecommendationsResponse


class SavedRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    analysis_id: UUID
    source: Literal["ollama", "groq", "rule_based_fallback"]
    model: str | None
    content_version: int
    created_at: datetime
    recommendations: RecommendationsResponse
    warnings: list[str]


class RecommendationVersionList(BaseModel):
    items: list[SavedRecommendation]


class InterviewAnswerState(BaseModel):
    answer_text: str | None = None
    is_practiced: bool = False
    hint_viewed: bool = False
    sample_answer_viewed: bool = False
    updated_at: datetime | None = None


class PersistentInterviewQuestion(BaseModel):
    id: UUID
    position: int = Field(ge=1, le=5)
    category: QuestionCategory
    skill: str | None
    skill_status: SkillStatus
    difficulty: Difficulty
    question: str
    hint: str | None
    sample_answer: str | None
    answer: InterviewAnswerState


class PersistentInterviewSession(BaseModel):
    id: UUID
    analysis_id: UUID
    difficulty: Difficulty
    question_count: int
    generated_question_count: int
    include_answers: bool
    source: Literal["ollama", "groq", "rule_based_fallback"]
    model: str | None
    status: Literal["in_progress", "completed", "abandoned"]
    current_position: int
    generation_time_seconds: float | None
    sample_answer_status: str | None
    warnings: list[str]
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    questions: list[PersistentInterviewQuestion]


class PersistentInterviewSessionList(BaseModel):
    items: list[PersistentInterviewSession]


class RecentPreparation(BaseModel):
    recent_recommendations: list[SavedRecommendation]
    incomplete_interviews: list[PersistentInterviewSession]
    recent_interviews: list[PersistentInterviewSession]


class InterviewGenerationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    difficulty: Difficulty = "intermediate"
    question_count: int = Field(default=3, ge=1, le=5)
    include_answers: bool = True
    external_ai_consent: bool = False


class RecommendationGenerationInput(BaseModel):
    """Explicit, per-generation consent for sending minimized data to Groq."""

    model_config = ConfigDict(extra="forbid")

    external_ai_consent: bool = False


class InterviewAnswerUpdate(BaseModel):
    answer_text: str | None = Field(default=None, max_length=10_000)
    is_practiced: bool | None = None
    hint_viewed: bool | None = None
    sample_answer_viewed: bool | None = None

