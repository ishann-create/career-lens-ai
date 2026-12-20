"""Combine grounded Ollama explanations with authoritative Python skill gaps."""

from typing import Any
import re

from app.ai.ollama_service import OllamaServiceError
from app.ai.generation_provider import (
    GuidanceGenerationService,
    create_guidance_service,
    selected_model,
)
from app.ai.privacy import role_category
from app.schemas.recommendation import (
    LearningRoadmapItem,
    ProjectIdea,
    RecommendationsResponse,
    ResumeImprovement,
)


def _bounded(values: list[str], maximum: int = 20) -> list[str]:
    """Keep compact deterministic lists in stable case-insensitive order."""
    return sorted(dict.fromkeys(values), key=str.casefold)[:maximum]


def build_allowlisted_input(match: Any, gaps: dict[str, Any], context_chars: int = 10000) -> dict[str, Any]:
    """Build minimized data; raw resume, job description and title are excluded."""
    data = {
        "role_category": role_category(match.job_title),
        "overall_match_score": match.overall_score,
        "score_status": match.score_status,
        "matched_required_skills": _bounded(match.matched_required_skills),
        "missing_required_skills": _bounded(match.missing_required_skills),
        "matched_preferred_skills": _bounded(match.matched_preferred_skills),
        "missing_preferred_skills": _bounded(match.missing_preferred_skills),
        "relevant_strengths": _bounded(gaps.get("relevant_strengths", [])),
        "suggested_learning_order": _bounded(gaps.get("suggested_learning_order", [])),
        "suggested_learning_foundations": _bounded([
            foundation for group in (gaps.get("high_priority", []) + gaps.get("medium_priority", []))
            for foundation in group.get("suggested_foundations", [])
        ]),
    }
    # Deterministically reduce each list if unusually large data exceeds the context budget.
    while len(str(data)) > context_chars:
        largest = max((key for key, value in data.items() if isinstance(value, list) and value),
                      key=lambda key: len(data[key]), default=None)
        if largest is None:
            break
        data[largest] = data[largest][:-1]
    return data


def _roadmap(gaps: dict[str, Any], actions: dict[str, str]) -> list[LearningRoadmapItem]:
    """Keep Python's skill, order, priority, and requirement labels authoritative."""
    items = {item["skill"]: item for item in gaps.get("high_priority", []) + gaps.get("medium_priority", [])}
    order = gaps.get("suggested_learning_order", [])
    return [LearningRoadmapItem(
        skill=skill,
        priority=items[skill]["priority"],
        requirement_type=items[skill]["requirement_type"],
        reason=items[skill]["reason"],
        suggested_foundations=items[skill]["suggested_foundations"],
        action=actions.get(skill, f"Learn {skill} fundamentals and build a small hands-on exercise."),
    ) for skill in order if skill in items]


def _classification_is_consistent(generated: Any, data: dict[str, Any]) -> bool:
    """Reject prose that directly relabels a skill against Python's classification."""
    required = data["matched_required_skills"] + data["missing_required_skills"]
    preferred = data["matched_preferred_skills"] + data["missing_preferred_skills"]
    text_parts = [generated.career_assessment]
    text_parts.extend(item.suggestion + " " + item.rationale for item in generated.resume_improvements)
    text_parts.extend(item.skill + " " + item.action for item in generated.learning_suggestions)
    text_parts.extend(item.title + " " + item.description + " " + " ".join(item.skills) for item in generated.project_ideas)
    for text in text_parts:
        for skills, opposing_words in ((preferred, r"required|mandatory|must[- ]have"),
                                       (required, r"preferred|optional|nice[- ]to[- ]have")):
            for skill in skills:
                for found in re.finditer(re.escape(skill), text, re.IGNORECASE):
                    nearby = text[max(0, found.start() - 45): min(len(text), found.end() + 45)]
                    if re.search(opposing_words, nearby, re.IGNORECASE):
                        return False
    return True


def _fallback(match: Any, gaps: dict[str, Any], model: str) -> RecommendationsResponse:
    """Return safe deterministic advice when local inference is unavailable."""
    missing = gaps.get("high_priority", []) + gaps.get("medium_priority", [])
    improvements = [ResumeImprovement(
        suggestion=f"Add a specific project or work example involving {item['skill']} if you have that experience.",
        rationale="Concrete evidence helps a reader understand how you used the skill.",
    ) for item in missing[:2]]
    if len(improvements) < 2:
        improvements.append(ResumeImprovement(
            suggestion="Make relevant project outcomes and your individual contributions easy to scan.",
            rationale="Clear evidence helps reviewers assess relevant experience.",
        ))
    known = set(match.matched_required_skills + match.missing_required_skills
                + match.matched_preferred_skills + match.missing_preferred_skills
                + gaps.get("relevant_strengths", []))
    projects = []
    if known:
        projects = [ProjectIdea(
            title=f"Small {match.job_title or 'career'} skills project"[:100],
            description="Build a focused application that demonstrates selected target skills and document the decisions and results.",
            skills=sorted(known, key=str.casefold)[:3],
        )]
    if not projects:
        projects = [ProjectIdea(title="Focused portfolio project", description="Build a small project related to the target role and describe your implementation decisions.", skills=[])]
    roadmap = _roadmap(gaps, {})
    assessment = (
        "The rule-based match report shows an estimated alignment of "
        f"{match.overall_score}% with the supplied role. This score is not a hiring prediction."
        if match.overall_score is not None else
        "The match report does not have enough classified requirements to calculate an overall score."
    )
    return RecommendationsResponse(
        available=False, source="rule_based_fallback", model=model,
        career_assessment=assessment, resume_improvements=improvements,
        learning_roadmap=roadmap, project_ideas=projects,
        generation_time_seconds=None, validation_status="fallback",
    )


def generate_recommendations(
    match: Any, gaps: dict[str, Any], service: GuidanceGenerationService | None = None,
    external_ai_consent: bool = False,
) -> RecommendationsResponse:
    """Generate bounded content while validating all model skill references."""
    active_service = service
    try:
        active_service = active_service or create_guidance_service(external_ai_consent)
    except Exception:
        return _fallback(match, gaps, selected_model(external_ai_consent))
    if active_service is None:
        return _fallback(match, gaps, selected_model(external_ai_consent))
    settings = active_service.settings
    fallback = _fallback(match, gaps, settings.model)
    try:
        input_budget = max(1000, (settings.num_ctx - settings.num_predict - 600) * 2)
        data = build_allowlisted_input(match, gaps, input_budget)
        generated_result = active_service.generate(data)
        generated = generated_result.recommendation
        if not _classification_is_consistent(generated, data):
            raise OllamaServiceError("The generated text contradicted a supplied skill classification.")
        allowed = {skill.casefold(): skill for values in data.values() if isinstance(values, list) for skill in values}
        allowed.update({skill.casefold(): skill for item in gaps.get("high_priority", []) + gaps.get("medium_priority", [])
                        for skill in [item["skill"], *item.get("suggested_foundations", [])]})
        actions: dict[str, str] = {}
        for suggestion in generated.learning_suggestions:
            canonical = allowed.get(suggestion.skill.casefold())
            if canonical is None:
                raise OllamaServiceError("The model referenced a skill outside the supplied results.")
            actions[canonical] = suggestion.action
        projects: list[ProjectIdea] = []
        for project in generated.project_ideas:
            canonical_skills = []
            for skill in project.skills:
                canonical = allowed.get(skill.casefold())
                if canonical is None:
                    raise OllamaServiceError("The model referenced a skill outside the supplied results.")
                canonical_skills.append(canonical)
            projects.append(ProjectIdea(title=project.title, description=project.description, skills=canonical_skills))
        return RecommendationsResponse(
            available=True, source=getattr(active_service, "provider_source", "ollama"), model=settings.model,
            career_assessment=generated.career_assessment,
            resume_improvements=generated.resume_improvements,
            learning_roadmap=_roadmap(gaps, actions), project_ideas=projects,
            generation_time_seconds=generated_result.duration_seconds,
            validation_status="validated",
        )
    except Exception as error:
        safe_failure_codes = {
            "connection_failure", "timeout", "rate_limited", "provider_error",
            "truncated", "invalid_json", "schema_mismatch", "empty_response",
            "invalid_response", "question_validation_failed",
        }
        failure_code = getattr(error, "diagnostic_code", None)
        if getattr(active_service, "provider_source", None) == "groq" and failure_code in safe_failure_codes:
            return fallback.model_copy(update={"validation_status": f"fallback_{failure_code}"})
        return fallback
