"""Stored recommendation snapshots fail closed and retain their provenance."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.schemas.recommendation import ProjectIdea, RecommendationsResponse, ResumeImprovement
from app.services.persistent_guidance_service import (
    StoredGuidanceInvalid,
    _recommendation_dto,
)


def _recommendation() -> RecommendationsResponse:
    return RecommendationsResponse(
        available=False,
        source="rule_based_fallback",
        model="synthetic-model",
        career_assessment="Synthetic fallback based on saved analysis evidence.",
        resume_improvements=[
            ResumeImprovement(suggestion="Add accurate project evidence.", rationale="Evidence is useful."),
            ResumeImprovement(suggestion="Clarify results.", rationale="Specificity helps reviewers."),
        ],
        learning_roadmap=[],
        project_ideas=[ProjectIdea(title="Practice project", description="Build a synthetic demo.", skills=[])],
        generation_time_seconds=None,
        validation_status="fallback",
    )


def _row(content: dict[str, object], *, source: str = "rule_based_fallback"):
    return SimpleNamespace(
        id=uuid4(),
        analysis_id=uuid4(),
        generation_source=source,
        model_name="synthetic-model",
        content=content,
        content_version=1,
        created_at=datetime.now(UTC),
        warnings=[],
    )


def test_stored_recommendations_reject_unknown_fields():
    content = _recommendation().model_dump(mode="json")
    content["unapproved_private_field"] = "synthetic secret"
    with pytest.raises(StoredGuidanceInvalid):
        _recommendation_dto(_row(content))


def test_stored_recommendation_provenance_must_match_source_column():
    content = _recommendation().model_dump(mode="json")
    with pytest.raises(StoredGuidanceInvalid):
        _recommendation_dto(_row(content, source="ollama"))


def test_stored_recommendation_rejects_unsupported_content_version():
    row = _row(_recommendation().model_dump(mode="json"))
    row.content_version = 2
    with pytest.raises(StoredGuidanceInvalid):
        _recommendation_dto(row)


def test_stored_groq_recommendation_provenance_round_trips():
    content = _recommendation().model_copy(update={"available": True, "source": "groq"})
    row = _row(content.model_dump(mode="json"), source="groq")
    assert _recommendation_dto(row).recommendations.source == "groq"
    assert _recommendation_dto(row).recommendations.available is True


def test_database_provenance_constraints_allow_groq_without_dropping_existing_sources():
    from app.models import InterviewSession, Recommendation

    recommendation_checks = " ".join(str(item.sqltext) for item in Recommendation.__table__.constraints if hasattr(item, "sqltext"))
    interview_checks = " ".join(str(item.sqltext) for item in InterviewSession.__table__.constraints if hasattr(item, "sqltext"))
    for source in ("ollama", "groq", "rule_based_fallback"):
        assert source in recommendation_checks
        assert source in interview_checks
