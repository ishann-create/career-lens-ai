"""Demonstrate interview questions with synthetic matching information."""

from types import SimpleNamespace

from app.ai.ollama_service import OllamaService
from app.schemas.interview import InterviewDiagnostics
from app.services.interview_service import _fallback_response, generate_interview_questions, plan_interview_topics


def demo_match():
    return SimpleNamespace(
        job_title="Python Backend Developer",
        candidate_skills=["Python", "FastAPI", "Git"],
        matched_required_skills=["Python", "FastAPI"],
        missing_required_skills=["PostgreSQL", "Docker"],
        matched_preferred_skills=["Git"], missing_preferred_skills=["AWS"],
        matched_unclassified_skills=[], unclassified_skills=[],
    )


def main() -> None:
    match = demo_match()
    difficulty = "intermediate"
    question_count = 3
    gaps = {
        "high_priority": [{"skill": "PostgreSQL"}, {"skill": "Docker"}],
        "medium_priority": [{"skill": "AWS"}], "review_priority": [],
    }
    service = OllamaService()
    health = service.health()
    settings = service.settings
    print(f"Ollama server available: {health['available']}")
    print(f"Configured model available: {health['model_available']}")
    print(f"Configured settings: model={settings.model}, temperature={settings.temperature}, num_ctx={settings.num_ctx}, "
          f"num_predict={settings.num_predict}, timeout_seconds={settings.timeout_seconds}, "
          f"max_retries={settings.max_retries}")
    rejected_questions: list[dict[str, object]] = []
    if health["ready"]:
        result = generate_interview_questions(
            match, difficulty, question_count, True, service, gaps,
            rejection_callback=rejected_questions.append,
        )
    else:
        topics = plan_interview_topics(match, difficulty, question_count, gaps)
        fallback_reason = (
            "Ollama server is unavailable." if not health["available"]
            else "Configured Ollama model is unavailable."
        )
        diagnostics = InterviewDiagnostics(
            server_available=health["available"], model_available=health["model_available"],
            fallback_reason=fallback_reason,
        )
        result = _fallback_response(
            topics, match.job_title, difficulty, True, service.settings.model,
            fallback_reason, diagnostics,
        )

    print(f"Model: {result.model}")
    print(f"Generation source: {result.source}")
    print(f"Difficulty: {result.difficulty}")
    print(f"Generation time: {result.generation_time_seconds}")
    print(f"Validation status: {'validated AI output' if result.available else 'rule-based fallback'}")
    if rejected_questions:
        print("Rejected Ollama questions (synthetic demo only):")
        for rejection in rejected_questions:
            if rejection.get("kind") == "sample_answer":
                print(f"  Question index: {rejection['question_index']}")
                print(f"  Sample answer omitted: {rejection['reason']}")
                continue
            print(f"  Attempt: {rejection['attempt']}")
            print(f"  Question index: {rejection['question_index']}")
            print(f"  Expected skill: {rejection['expected_skill'] or 'general'}")
            print(f"  Expected category: {rejection['expected_category'] or 'unknown'}")
            print(f"  Rejected AI question: {rejection['actual_question'] or 'unavailable'}")
            print(f"  Validation failure: {rejection['validation_failure_reason']}")
    diagnostic = result.diagnostics
    print(f"Generation attempts: {diagnostic.generation_attempt_count}")
    print(f"Completion reason: {diagnostic.completion_reason or 'not received'}")
    print(f"Input tokens: {diagnostic.input_token_count if diagnostic.input_token_count is not None else 'unavailable'}")
    print(f"Output tokens: {diagnostic.output_token_count if diagnostic.output_token_count is not None else 'unavailable'}")
    print(f"JSON parsing: {diagnostic.json_parsing_status}")
    print(f"Schema validation: {diagnostic.schema_validation_status}")
    print(f"Question validation: {diagnostic.question_validation_status}")
    print(f"Sample-answer validation: {diagnostic.sample_answer_validation_status}")
    print(f"Fallback reason: {diagnostic.fallback_reason or 'none'}")
    print(f"Exception class: {diagnostic.exception_class or 'none'}")
    for question in result.questions:
        print(f"\n{question.id}. [{question.category}] {question.question}")
        print(f"   Selected topic: {question.skill or 'general'} ({question.skill_status})")
        print(f"   Hint: {question.hint}")
        print(f"   Sample answer: {question.sample_answer or 'Not included'}")
    for warning in result.warnings:
        print(f"Warning: {warning}")


if __name__ == "__main__":
    main()
