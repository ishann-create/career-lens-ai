"""Regression tests for deterministic skill-gap analysis."""
from types import SimpleNamespace
import pytest
from app.services.skill_gap_analyzer import SkillPrerequisiteError, analyze_skill_gaps, load_prerequisites, validate_prerequisites

@pytest.fixture
def match():
    return SimpleNamespace(candidate_skills=["Python", "SQL", "Git", "React"],
        required_skills=["FastAPI", "Docker", "Kubernetes"], preferred_skills=["PostgreSQL"],
        unclassified_skills=["Linux"], additional_candidate_skills=["React"])

def test_priorities_foundations_and_category_counts(match):
    result=analyze_skill_gaps(match)
    assert [item["skill"] for item in result["high_priority"]] == ["Docker", "FastAPI", "Kubernetes"]
    assert [item["skill"] for item in result["medium_priority"]] == ["PostgreSQL"]
    assert result["summary"]["total_unique_missing_skills"] == 5
    assert result["high_priority"][1]["foundations_already_detected"] == ["Python"]
    assert result["suggested_learning_order"] == ["Docker", "FastAPI", "Kubernetes", "PostgreSQL"]
    assert result["category_analysis"]["backend"]["coverage_percentage"] == 0.0
    assert result["category_analysis"]["cloud"]["coverage_percentage"] is None

def test_unclassified_is_review_not_mandatory(match):
    result=analyze_skill_gaps(match)
    assert [gap["skill"] for gap in result["review_priority"]] == ["Linux"]
    assert result["summary"]["missing_required_count"] == 3

def test_dictionary_detects_unknown_duplicate_self_and_cycles():
    with pytest.raises(SkillPrerequisiteError, match="Unknown"):
        validate_prerequisites({"UnknownSkill": ["Python"]})
    with pytest.raises(SkillPrerequisiteError, match="Duplicate"):
        validate_prerequisites({"FastAPI": ["Python", "Python"]})
    with pytest.raises(SkillPrerequisiteError, match="itself"):
        validate_prerequisites({"Python": ["Python"]})
    with pytest.raises(SkillPrerequisiteError, match="cycle"):
        validate_prerequisites({"React": ["Next.js"], "Next.js": ["React"]})

def test_empty_dictionary_and_skill_without_foundations(match):
    result=analyze_skill_gaps(match, prerequisites={})
    assert result["suggested_learning_order"] == ["Docker", "FastAPI", "Kubernetes", "PostgreSQL"]
    assert load_prerequisites()

def test_perfect_match_has_no_gaps():
    data=SimpleNamespace(candidate_skills=["Python", "Docker"], required_skills=["Python"],
        preferred_skills=["Docker"], unclassified_skills=[], additional_candidate_skills=[])
    result=analyze_skill_gaps(data)
    assert result["high_priority"] == [] and result["medium_priority"] == []
    assert result["summary"]["total_unique_missing_skills"] == 0



def test_learning_order_prioritizes_required_and_deduplicates_foundations():
    data=SimpleNamespace(candidate_skills=["Python"], required_skills=["Kubernetes"], preferred_skills=["FastAPI"],
        unclassified_skills=[], additional_candidate_skills=[])
    result=analyze_skill_gaps(data)
    assert result["suggested_learning_order"] == ["Docker", "Kubernetes", "FastAPI"]
