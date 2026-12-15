"""Run a synthetic end-to-end local Ollama recommendation demonstration."""

from app.ai.ollama_service import OllamaService, OllamaServiceError
from app.services.recommendation_service import _fallback, generate_recommendations


class DemoMatch:
    filename = "synthetic_resume.pdf"
    job_title = "Python Backend Developer"
    overall_score = 75.0
    score_status = "complete"
    matched_required_skills = ["Python", "FastAPI"]
    missing_required_skills = ["PostgreSQL", "Docker"]
    matched_preferred_skills = ["Git"]
    missing_preferred_skills = ["AWS"]


def demo_gaps():
    return {
        "relevant_strengths": ["Python", "FastAPI", "Git"],
        "suggested_learning_order": ["PostgreSQL", "Docker", "AWS"],
        "high_priority": [
            {"skill": "PostgreSQL", "priority": "high", "requirement_type": "required", "reason": "Required by the job description; not detected in the resume.", "suggested_foundations": []},
            {"skill": "Docker", "priority": "high", "requirement_type": "required", "reason": "Required by the job description; not detected in the resume.", "suggested_foundations": []},
        ],
        "medium_priority": [
            {"skill": "AWS", "priority": "medium", "requirement_type": "preferred", "reason": "Preferred by the job description; not detected in the resume.", "suggested_foundations": []},
        ],
    }


def main():
    service = OllamaService()
    health = service.health()
    print(f"Model: {service.settings.model}")
    if not health["ready"]:
        print("Recommendation source: rule_based_fallback")
        print("Validation/fallback status: Ollama server or configured model is unavailable")
        result = _fallback(DemoMatch(), demo_gaps(), service.settings.model)
    else:
        result = generate_recommendations(DemoMatch(), demo_gaps(), service)
    print(f"Recommendation source: {result.source}")
    print(f"Generation duration: {result.generation_time_seconds}")
    print(f"Validation/fallback status: {result.validation_status}")
    print(f"Career assessment: {result.career_assessment}")
    print("Resume improvements:")
    for item in result.resume_improvements:
        print(f"- {item.suggestion} ({item.rationale})")
    print("Learning roadmap:")
    for item in result.learning_roadmap:
        print(f"- {item.skill} [{item.requirement_type}/{item.priority}]: {item.action}")
    print("Practical project ideas:")
    for item in result.project_ideas:
        print(f"- {item.title}: {item.description} Skills: {', '.join(item.skills)}")
    aws = next((item for item in result.learning_roadmap if item.skill == "AWS"), None)
    print(f"AWS classification preserved as preferred: {bool(aws and aws.requirement_type == 'preferred')}")


if __name__ == "__main__":
    main()
