"""Explicit, synthetic-data-only smoke demo for Groq generation.

Without ``--live`` this script makes no external requests. The live mode sends
only the minimized synthetic skills and scores assembled by the application.
It never connects to PostgreSQL or prints prompts, model output, or credentials.
"""

from __future__ import annotations

import argparse
from types import SimpleNamespace

from app.ai.generation_provider import configured_provider
from app.services.interview_service import generate_interview_questions
from app.services.recommendation_service import generate_recommendations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="send synthetic data to the configured Groq endpoint")
    args = parser.parse_args()
    print(f"Selected provider: {configured_provider()}")
    if not args.live:
        print("No request sent. Review the synthetic-only data flow, then rerun with --live to call Groq.")
        return 0
    if configured_provider() != "groq":
        print("Live demo stopped: set AI_PROVIDER=groq in the selected backend environment first.")
        return 2

    match = SimpleNamespace(
        job_title="Software Developer",
        overall_score=68.0,
        score_status="calculated",
        matched_required_skills=["Python", "Git"],
        missing_required_skills=["PostgreSQL"],
        matched_preferred_skills=["Docker"],
        missing_preferred_skills=["AWS"],
        matched_unclassified_skills=[],
        unclassified_skills=[],
    )
    gaps = {
        "relevant_strengths": ["Python", "Git", "Docker"],
        "suggested_learning_order": ["PostgreSQL", "AWS"],
        "high_priority": [{"skill": "PostgreSQL", "priority": "high", "requirement_type": "required",
                           "reason": "Required skill not detected.", "suggested_foundations": []}],
        "medium_priority": [{"skill": "AWS", "priority": "medium", "requirement_type": "preferred",
                             "reason": "Preferred skill not detected.", "suggested_foundations": []}],
    }

    recommendations = generate_recommendations(match, gaps, external_ai_consent=True)
    print("Recommendation generation:")
    print(f"  source={recommendations.source}")
    print(f"  model={recommendations.model}")
    print(f"  duration_seconds={recommendations.generation_time_seconds}")
    print(f"  validation={recommendations.validation_status}")
    if not recommendations.available:
        print(f"  fallback_reason={recommendations.validation_status}")

    interview = generate_interview_questions(
        match, difficulty="intermediate", question_count=3, include_answers=True,
        gaps=gaps, external_ai_consent=True,
    )
    print("Interview generation:")
    print(f"  source={interview.source}")
    print(f"  model={interview.model}")
    print(f"  duration_seconds={interview.generation_time_seconds}")
    print(f"  validation={interview.diagnostics.question_validation_status}")
    print(f"  generation_attempts={interview.diagnostics.generation_attempt_count}")
    print(f"  input_tokens={interview.diagnostics.input_token_count}")
    print(f"  output_tokens={interview.diagnostics.output_token_count}")
    if not interview.available:
        print(f"  fallback_reason={interview.diagnostics.fallback_reason or 'generation unavailable'}")
    return 0 if recommendations.available and interview.available else 1


if __name__ == "__main__":
    raise SystemExit(main())
