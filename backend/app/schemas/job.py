"""Pydantic schemas used by the job description analysis API."""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class JobAnalysisRequest(BaseModel):
    """Validated input for one plain-text job description."""

    job_title: str | None = Field(default=None, max_length=200)
    job_description: str = Field(min_length=20, max_length=20_000)

    @field_validator("job_title")
    @classmethod
    def clean_optional_title(cls, value: str | None) -> str | None:
        """Trim a supplied title and treat an empty title as unspecified."""
        if value is None:
            return None
        cleaned_value = value.strip()
        return cleaned_value or None

    @field_validator("job_description")
    @classmethod
    def reject_whitespace_only_description(cls, value: str) -> str:
        """Require meaningful text while preserving the user's original text."""
        if not value.strip():
            raise ValueError("Job description cannot contain only whitespace.")
        return value


class JobEmbeddingResponse(BaseModel):
    """Public embedding status and metadata, without exposing vector values."""

    available: bool
    model_name: str | None
    dimension: int | None
    total_chunks: int | None
    total_tokens: int | None
    normalized: bool | None


class JobAnalysisResponse(BaseModel):
    """Structured skills, experience, and embedding metadata for a job."""

    job_title: str | None
    job_description: str
    cleaned_job_description: str
    word_count: int
    character_count: int
    skills: dict[str, list[str]]
    all_skills: list[str]
    total_skills: int
    required_skills: list[str]
    preferred_skills: list[str]
    unclassified_skills: list[str]
    experience_min: float | None
    experience_max: float | None
    embedding: JobEmbeddingResponse

    @classmethod
    def from_analysis_result(cls, result: Any) -> "JobAnalysisResponse":
        """Convert an internal result to a response that contains no vectors."""
        embedding_result = result.embedding_result
        if embedding_result is None:
            embedding = JobEmbeddingResponse(
                available=False,
                model_name=result.embedding_model_name,
                dimension=None,
                total_chunks=None,
                total_tokens=None,
                normalized=None,
            )
        else:
            embedding = JobEmbeddingResponse(
                available=True,
                model_name=embedding_result.model_name,
                dimension=embedding_result.embedding_dimension,
                total_chunks=embedding_result.chunk_count,
                total_tokens=embedding_result.original_token_count,
                normalized=embedding_result.normalized,
            )

        return cls(
            job_title=result.job_title,
            job_description=result.job_description,
            cleaned_job_description=result.cleaned_job_description,
            word_count=len(result.cleaned_job_description.split()),
            character_count=len(result.cleaned_job_description),
            skills=result.skills,
            all_skills=result.all_skills,
            total_skills=result.total_skills,
            required_skills=result.required_skills,
            preferred_skills=result.preferred_skills,
            unclassified_skills=result.unclassified_skills,
            experience_min=result.experience_min,
            experience_max=result.experience_max,
            embedding=embedding,
        )
