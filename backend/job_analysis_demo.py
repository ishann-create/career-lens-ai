"""Run job analysis on synthetic descriptions for four common roles."""

from app.services.job_analyzer import analyze_job_description


SYNTHETIC_JOBS = [
    (
        "Python Backend Developer",
        """Required skills:
- Python
- FastAPI
- PostgreSQL
Preferred skills:
- Docker
- AWS
Experience: 3+ years of experience.""",
    ),
    (
        "React Frontend Developer",
        """Minimum qualifications:
- React and TypeScript are required.
Nice to have:
- Next.js
- Tailwind CSS
At least 2 years of frontend experience.""",
    ),
    (
        "Machine Learning Engineer",
        """Essential skills include Python and PyTorch.
Scikit-learn is preferred, and AWS is a bonus.
3-5 years of machine learning experience.""",
    ),
    (
        "Entry-level Software Engineer",
        """Entry-level position. Freshers welcome.
Python and Git are nice to have.
No previous professional experience is required.""",
    ),
]


def main() -> None:
    """Analyze synthetic roles and print concise rule and model metadata."""
    for title, description in SYNTHETIC_JOBS:
        result = analyze_job_description(description, title)
        print(f"\nJob title: {result.job_title}")
        print(f"Required skills: {result.required_skills}")
        print(f"Preferred skills: {result.preferred_skills}")
        print(f"Unclassified skills: {result.unclassified_skills}")
        print(
            "Experience range: "
            f"{result.experience_min} to {result.experience_max} years"
        )
        print(f"Total skills: {result.total_skills}")
        if result.embedding_result is None:
            print("Embedding dimensions: unavailable")
        else:
            print(
                "Embedding dimensions: "
                f"{result.embedding_result.embedding_dimension}"
            )


if __name__ == "__main__":
    main()
