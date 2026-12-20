"""Offline tests for grounding and authoritative skill gap preservation."""

from types import SimpleNamespace

from app.ai.ollama_service import OllamaSettings
from app.schemas.recommendation import (
    GeneratedRecommendation,
    LearningSuggestion,
    ProjectIdea,
    ResumeImprovement,
)
from app.services.recommendation_service import build_allowlisted_input, generate_recommendations


def match():
    return SimpleNamespace(
        filename="resume.pdf", job_title="Python Backend Developer", overall_score=75.0,
        score_status="complete", matched_required_skills=["Python", "FastAPI", "Git"],
        missing_required_skills=["PostgreSQL", "Docker"], matched_preferred_skills=[],
        missing_preferred_skills=["AWS"],
    )


def gaps():
    return {
        "relevant_strengths": ["Python", "FastAPI", "Git"],
        "suggested_learning_order": ["PostgreSQL", "Docker", "AWS"],
        "high_priority": [
            {"skill": "PostgreSQL", "priority": "high", "requirement_type": "required", "reason": "Required; not detected.", "suggested_foundations": []},
            {"skill": "Docker", "priority": "high", "requirement_type": "required", "reason": "Required; not detected.", "suggested_foundations": []},
        ],
        "medium_priority": [
            {"skill": "AWS", "priority": "medium", "requirement_type": "preferred", "reason": "Preferred; not detected.", "suggested_foundations": []},
        ],
    }


class FakeService:
    settings = OllamaSettings()

    def __init__(self, output):
        self.output = output
        self.input = None

    def generate(self, data):
        from app.ai.ollama_service import RecommendationGeneration
        self.input = data
        return RecommendationGeneration(self.output, 1.23)


def generated(skill="AWS", assessment="The supplied results show relevant Python experience."):
    return GeneratedRecommendation(
        career_assessment=assessment,
        resume_improvements=[
            ResumeImprovement(suggestion="Describe a Python project.", rationale="Shows evidence."),
            ResumeImprovement(suggestion="Add measurable results.", rationale="Adds context."),
        ],
        learning_suggestions=[LearningSuggestion(skill=skill, action="Build a small exercise.")],
        project_ideas=[ProjectIdea(title="Deployment demo", description="Deploy a small API.", skills=["Python", skill])],
    )


def test_input_is_allowlisted_and_excludes_personal_or_raw_content():
    source = match()
    source.email = "private@example.com"
    source.resume_text = "private resume contents"
    data = build_allowlisted_input(source, gaps())
    serialized = str(data)
    assert "private@example.com" not in serialized
    assert "private resume contents" not in serialized
    assert data["missing_preferred_skills"] == ["AWS"]
    assert "required" not in str(data["missing_preferred_skills"])


def test_success_preserves_python_score_and_required_preferred_classification():
    expected = generated()
    service = FakeService(expected)
    result = generate_recommendations(match(), gaps(), service)
    assert result.available is True
    assert result.source == "ollama"
    assert result.generation_time_seconds == 1.23
    assert result.resume_improvements == expected.resume_improvements
    assert result.project_ideas[0].title == expected.project_ideas[0].title
    labels = {item.skill: (item.priority, item.requirement_type) for item in result.learning_roadmap}
    assert labels == {"PostgreSQL": ("high", "required"), "Docker": ("high", "required"), "AWS": ("medium", "preferred")}
    assert service.input["overall_match_score"] == 75.0


def test_groq_service_is_labeled_as_groq_without_changing_score_or_gap_metadata():
    class GroqFake(FakeService):
        provider_source = "groq"

    result = generate_recommendations(match(), gaps(), GroqFake(generated()))
    assert result.available is True
    assert result.source == "groq"
    assert result.generation_time_seconds == 1.23
    assert {item.skill: item.requirement_type for item in result.learning_roadmap} == {
        "PostgreSQL": "required", "Docker": "required", "AWS": "preferred",
    }


def test_unsupported_skill_reference_uses_labeled_fallback():
    result = generate_recommendations(match(), gaps(), FakeService(generated("Kubernetes")))
    assert result.available is False
    assert result.source == "rule_based_fallback"
    assert result.validation_status == "fallback"
    labels = {item.skill: item.requirement_type for item in result.learning_roadmap}
    assert labels["AWS"] == "preferred"


def test_declining_groq_consent_uses_rule_based_recommendations(monkeypatch):
    from app.ai import generation_provider

    monkeypatch.setattr(generation_provider, "configured_provider", lambda: "groq")
    result = generate_recommendations(match(), gaps(), external_ai_consent=False)
    assert result.available is False
    assert result.source == "rule_based_fallback"
    assert result.model == "external consent required"


def test_groq_rate_limit_keeps_fallback_source_and_safe_cooldown_status():
    from app.ai.groq_service import GroqServiceError

    class RateLimited(FakeService):
        provider_source = "groq"

        def generate(self, data):
            raise GroqServiceError("safe", diagnostic_code="rate_limited")

    result = generate_recommendations(match(), gaps(), RateLimited(None))
    assert result.available is False
    assert result.source == "rule_based_fallback"
    assert result.validation_status == "fallback_rate_limited"


def test_conflicting_required_preferred_claim_uses_fallback():
    result = generate_recommendations(match(), gaps(), FakeService(generated(assessment="AWS is required for this job.")))
    assert result.available is False
    assert result.source == "rule_based_fallback"
    assert next(item for item in result.learning_roadmap if item.skill == "AWS").requirement_type == "preferred"


def test_service_failure_uses_fallback(monkeypatch):
    class FailedService(FakeService):
        def generate(self, data):
            raise TimeoutError("private detail")
    result = generate_recommendations(match(), gaps(), FailedService(None))
    assert not result.available
    assert result.source == "rule_based_fallback"
