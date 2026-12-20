"""Compare real matching output for inline and multiline job skill headings.

Run from the ``backend`` directory with ``python analysis_accuracy_demo.py``.
The candidate and job description are synthetic. The script uses the regular
resume skill extractor and matching engine and does not access the database.
"""

import re

from app.services.matching_engine import MatchResult, analyze_resume_job_match
from app.services.resume_processor import ProcessedResume
from app.services.skill_extractor import extract_skills
from app.services.text_preprocessor import clean_resume_text


SYNTHETIC_RESUME = (
    "Frontend developer skills: HTML, CSS, JavaScript, React, TypeScript, and Git. "
    "Developed responsive web applications and integrated backend APIs."
)
JOB_TITLE = "Frontend Developer"

INLINE_JOB_DESCRIPTION = """Required skills: HTML, CSS, JavaScript, React, TypeScript, Git, Docker, Python.
Preferred skills: AWS, PostgreSQL, GraphQL, Redux.
The candidate must have experience developing responsive web applications and integrating backend APIs."""

MULTILINE_JOB_DESCRIPTION = """Required skills:
- HTML
- CSS
- JavaScript
- React
- TypeScript
- Git
- Docker
- Python

Preferred skills:
- AWS
- PostgreSQL
- GraphQL
- Redux

The candidate must have experience developing responsive web applications and integrating backend APIs."""

_EMAIL = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_URL = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_PHONE = re.compile(r"(?<!\w)(?:\+?\d[\d ().-]{7,}\d)(?!\w)")


def _sanitize_warning(warning: str) -> str:
    """Keep warnings concise and strip common personal identifiers."""
    sanitized = _EMAIL.sub("[email removed]", warning)
    sanitized = _URL.sub("[link removed]", sanitized)
    sanitized = _PHONE.sub("[phone removed]", sanitized)
    sanitized = " ".join(sanitized.split())
    return sanitized[:240] + ("…" if len(sanitized) > 240 else "")


def _print_list(label: str, values: list[str]) -> None:
    print(f"{label}: {', '.join(values) if values else 'None'}")


def _print_result(label: str, result: MatchResult) -> None:
    print(f"\n--- {label} ---")
    _print_list("Extracted resume skills", result.candidate_skills)
    _print_list("Classified required skills", result.required_skills)
    _print_list("Classified preferred skills", result.preferred_skills)
    _print_list("Matched required skills", result.matched_required_skills)
    _print_list("Missing required skills", result.missing_required_skills)
    _print_list("Matched preferred skills", result.matched_preferred_skills)
    _print_list("Missing preferred skills", result.missing_preferred_skills)
    print(f"Required coverage: {result.required_skill_coverage}%")
    print(f"Preferred coverage: {result.preferred_skill_coverage}%")
    print(f"Semantic similarity: {result.semantic_similarity}")
    print(f"Overall match score: {result.overall_score}")
    print(f"Scoring status: {result.score_status}")
    warnings = [_sanitize_warning(warning) for warning in result.warnings]
    _print_list("Sanitized warnings", warnings)


def main() -> None:
    """Run the synthetic case through the production matching pipeline."""
    cleaned_resume = clean_resume_text(SYNTHETIC_RESUME)
    resume = ProcessedResume(
        filename="synthetic_frontend_resume.txt",
        page_count=None,
        extracted_text=SYNTHETIC_RESUME,
        cleaned_text=cleaned_resume,
    )
    extracted = extract_skills(cleaned_resume)["all_skills"]
    print("Synthetic accuracy demonstration (no database access).")
    _print_list("Extracted resume skills", extracted)

    inline_result = analyze_resume_job_match(
        resume,
        INLINE_JOB_DESCRIPTION,
        JOB_TITLE,
    )
    multiline_result = analyze_resume_job_match(
        resume,
        MULTILINE_JOB_DESCRIPTION,
        JOB_TITLE,
    )

    print("\nHeading format comparison:")
    print(f"Inline required: {inline_result.required_skills}")
    print(f"Multiline required: {multiline_result.required_skills}")
    print(f"Inline preferred: {inline_result.preferred_skills}")
    print(f"Multiline preferred: {multiline_result.preferred_skills}")
    classifications_match = (
        inline_result.required_skills == multiline_result.required_skills
        and inline_result.preferred_skills == multiline_result.preferred_skills
        and inline_result.unclassified_skills == multiline_result.unclassified_skills
    )
    print(f"Classifications match: {'yes' if classifications_match else 'no'}")

    _print_result("Inline headings", inline_result)
    _print_result("Multiline headings", multiline_result)

    if not classifications_match:
        raise SystemExit("Inline and multiline skill headings produced different classifications.")


if __name__ == "__main__":
    main()
