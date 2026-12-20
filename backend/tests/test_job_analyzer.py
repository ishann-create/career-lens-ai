"""Tests for text-only job analysis and its FastAPI endpoint."""

import asyncio

import httpx
import numpy as np
import pytest

from app.ai import embedding_service
from app.ai.embedding_service import (
    DocumentEmbeddingResult,
    EmbeddingModelUnavailable,
    EmbeddingSettings,
)
from app.main import app
from app.schemas.job import JobAnalysisRequest
from app.services import job_analyzer
from app.services.job_analyzer import (
    analyze_job_description,
    extract_experience_requirement,
)
from app.services.skill_extractor import SKILL_CATEGORIES, find_skill_mentions
from workspace_auth import configure_workspace_client


VALID_DESCRIPTION = """Python Backend Developer
Required skills:
- Python and FastAPI
- Must have PostgreSQL
Preferred skills:
- AWS would be a plus
- Docker nice to have
Experience: 2-5 years of experience."""


def fake_embedding(text: str, *, settings: EmbeddingSettings) -> DocumentEmbeddingResult:
    """Return safe deterministic metadata without loading a model."""
    token_count = len(text.split())
    vector = np.zeros((1, 384), dtype=np.float32)
    document_vector = np.zeros(384, dtype=np.float32)
    document_vector[0] = 1.0
    return DocumentEmbeddingResult(
        chunk_embeddings=vector,
        document_embedding=document_vector,
        chunk_count=1,
        original_token_count=token_count,
        embedding_dimension=384,
        model_name=settings.model_name,
        device=settings.device,
        normalized=True,
    )


@pytest.fixture(autouse=True)
def mocked_embedding_service(monkeypatch, authenticated_workspace):
    """Keep standard tests offline and avoid unnecessary model inference."""
    monkeypatch.setattr(embedding_service, "get_embedding_settings", EmbeddingSettings)
    monkeypatch.setattr(embedding_service, "generate_document_embedding", fake_embedding)


def post_job(payload: dict[str, object]) -> httpx.Response:
    """Send JSON to the app using HTTPX's in-process ASGI transport."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/jobs/analyze",
                json=payload,
            )

    return asyncio.run(send_request())


def test_valid_job_description_returns_structured_analysis():
    result = analyze_job_description(VALID_DESCRIPTION)

    assert result.job_title == "Python Backend Developer"
    assert result.job_description == VALID_DESCRIPTION
    assert "\nRequired skills:\n" in result.cleaned_job_description
    assert result.skills["programming_languages"] == ["Python"]
    assert result.skills["backend"] == ["FastAPI"]
    assert result.skills["databases"] == ["PostgreSQL"]
    assert result.required_skills == ["FastAPI", "PostgreSQL", "Python"]
    assert result.preferred_skills == ["AWS", "Docker"]
    assert result.unclassified_skills == []
    assert result.total_skills == len(result.all_skills) == 5
    assert result.experience_min == 2
    assert result.experience_max == 5
    assert result.embedding_result is not None


def test_provided_job_title_is_used_and_empty_title_is_treated_as_missing():
    provided = analyze_job_description(VALID_DESCRIPTION, "  Platform Engineer  ")
    assert provided.job_title == "Platform Engineer"

    no_title = analyze_job_description(
        "We are looking for a capable person to join our technical team."
    )
    assert no_title.job_title is None


def test_explicit_title_heading_is_extracted_conservatively():
    result = analyze_job_description(
        "Job Title: Data Engineer\nBuild reliable systems for a growing team."
    )
    assert result.job_title == "Data Engineer"


def test_inline_mixed_requirement_sentence_is_classified_by_nearby_cues():
    result = analyze_job_description(
        "Python is required but Docker is preferred for this role."
    )
    assert result.required_skills == ["Python"]
    assert result.preferred_skills == ["Docker"]
    assert result.unclassified_skills == []


def test_must_have_and_plus_word_are_supported():
    result = analyze_job_description(
        "Must have experience with Python and FastAPI. "
        "Knowledge of AWS would be a plus for the successful applicant."
    )
    assert result.required_skills == ["FastAPI", "Python"]
    assert result.preferred_skills == ["AWS"]


def test_bullet_sections_do_not_leak_into_later_unrelated_sections():
    result = analyze_job_description(
        "Requirements:\n- Python\nResponsibilities:\n- Docker"
    )
    assert result.required_skills == ["Python"]
    assert result.unclassified_skills == ["Docker"]

    same_line_sections = analyze_job_description(
        "Required skills: Python. Responsibilities: Docker builds are handled here."
    )
    assert same_line_sections.required_skills == ["Python"]
    assert same_line_sections.unclassified_skills == ["Docker"]

    indicator_headings = analyze_job_description(
        "Mandatory:\n- Python\nPlus:\n- Docker"
    )
    assert indicator_headings.required_skills == ["Python"]
    assert indicator_headings.preferred_skills == ["Docker"]


def test_unclassified_skills_and_duplicate_aliases_are_deterministic():
    result = analyze_job_description(
        "Python3, Python, and postgres are mentioned in this role description."
    )
    assert result.all_skills == ["PostgreSQL", "Python"]
    assert result.total_skills == 2
    assert result.unclassified_skills == ["PostgreSQL", "Python"]
    assert result.skills["databases"] == ["PostgreSQL"]


def test_required_classification_wins_when_skill_is_also_preferred():
    result = analyze_job_description(
        "Python is preferred, but Python is also required for this position."
    )
    assert result.required_skills == ["Python"]
    assert result.preferred_skills == []
    assert result.unclassified_skills == []


@pytest.mark.parametrize(
    ("description", "expected_skill"),
    [
        ("Python is required, but Python is preferred.", "Python"),
        ("Python is preferred, but Python is required.", "Python"),
        ("python3 is preferred, but Python is required.", "Python"),
        ("postgres is preferred, but PostgreSQL is required.", "PostgreSQL"),
        ("Python is required. Python is required again.", "Python"),
    ],
)
def test_requirement_priority_is_order_independent_and_uses_canonical_skills(
    description: str,
    expected_skill: str,
):
    result = analyze_job_description(description)

    assert result.required_skills == [expected_skill]
    assert result.preferred_skills == []
    assert result.unclassified_skills == []
    assert result.all_skills == [expected_skill]


def test_negated_requirement_is_not_returned_as_required():
    result = analyze_job_description(
        "Python is not required, and Docker is preferred for this role."
    )
    assert result.required_skills == []
    assert result.preferred_skills == ["Docker"]
    assert result.unclassified_skills == ["Python"]

    contracted_negation = analyze_job_description(
        "Python isn't mandatory for this position."
    )
    assert contracted_negation.required_skills == []
    assert contracted_negation.unclassified_skills == ["Python"]


def test_skills_are_canonical_and_all_twelve_categories_are_returned():
    result = analyze_job_description(
        "Required skills:\n- postgres\n- js programming experience."
    )
    assert tuple(result.skills) == SKILL_CATEGORIES
    assert result.all_skills == sorted(result.all_skills, key=str.casefold)
    assert "PostgreSQL" in result.all_skills


@pytest.mark.parametrize(
    ("description", "expected_min", "expected_max"),
    [
        ("Requires 2-5 years of experience.", 2.0, 5.0),
        ("Requires 2\u20135 years of relevant experience.", 2.0, 5.0),
        ("Requires 2 to 5 years of experience.", 2.0, 5.0),
        ("Minimum 3 years of experience is required.", 3.0, None),
        ("At least 4 years of experience is expected.", 4.0, None),
        ("Minimum 3 years", 3.0, None),
        ("At least 4 years", 4.0, None),
        ("Requires 3+ years of experience.", 3.0, None),
        ("Requires 1 year of experience.", 1.0, None),
        ("Requires 6 months of experience.", 0.5, None),
        ("Requires 18 months of experience.", 1.5, None),
        ("Requires 0-2 years of experience.", 0.0, 2.0),
        ("Experience:\n- Minimum 3 years", 3.0, None),
    ],
)
def test_experience_patterns(
    description: str,
    expected_min: float,
    expected_max: float | None,
):
    assert extract_experience_requirement(description) == (expected_min, expected_max)


@pytest.mark.parametrize(
    "description",
    [
        "Freshers welcome for this position.",
        "No prior experience required for applicants.",
    ],
)
def test_freshers_or_no_prior_experience_explicitly_means_zero(
    description: str,
):
    assert extract_experience_requirement(description) == (0.0, None)


def test_entry_level_without_explicit_experience_wording_is_not_assumed_zero():
    assert extract_experience_requirement("Entry-level positions are available.") == (
        None,
        None,
    )


def test_salary_calendar_year_contract_and_company_age_are_not_experience():
    description = (
        "Salary is 3-5 LPA. Company founded in 2019. "
        "The contract lasts 2 years and notice period is 1 month."
    )
    assert extract_experience_requirement(description) == (None, None)


def test_technology_specific_experience_is_not_mistaken_for_overall_experience():
    description = (
        "3 years of Python experience. Overall 5 years of professional experience."
    )
    assert extract_experience_requirement(description, find_skill_mentions(description)) == (
        5.0,
        None,
    )


def test_long_description_remains_available_for_analysis():
    description = (
        "Python backend role with clear responsibilities.\n"
        + "Synthetic responsibility detail for software delivery and collaboration. "
        * 190
        + "\nPreferred skills:\n- Docker"
    )
    assert 12_000 <= len(description) <= 15_000
    assert len(description) < 20_000

    result = analyze_job_description(description)

    assert result.job_description == description
    assert len(result.job_description) > 10_000
    assert result.cleaned_job_description
    assert result.all_skills == ["Docker", "Python"]
    assert result.total_skills == 2


def test_embedding_metadata_is_returned_without_raw_vectors():
    response = post_job({"job_description": VALID_DESCRIPTION})

    assert response.status_code == 200
    body = response.json()
    assert body["embedding"] == {
        "available": True,
        "model_name": "sentence-transformers/all-MiniLM-L6-v2",
        "dimension": 384,
        "total_chunks": 1,
        "total_tokens": len(body["cleaned_job_description"].split()),
        "normalized": True,
    }
    assert "document_embedding" not in body
    assert "chunk_embeddings" not in body
    assert body["character_count"] == len(body["cleaned_job_description"])
    assert body["word_count"] == len(body["cleaned_job_description"].split())


def test_model_unavailable_preserves_rule_based_results(monkeypatch):
    def unavailable(*_args, **_kwargs):
        raise EmbeddingModelUnavailable("The local model is unavailable.")

    monkeypatch.setattr(embedding_service, "generate_document_embedding", unavailable)
    result = analyze_job_description(VALID_DESCRIPTION)

    assert result.required_skills == ["FastAPI", "PostgreSQL", "Python"]
    assert result.embedding_result is None
    response = post_job({"job_description": VALID_DESCRIPTION})
    assert response.status_code == 200
    assert response.json()["embedding"]["available"] is False


@pytest.mark.parametrize(
    ("payload", "expected_status"),
    [
        ({}, 422),
        ({"job_description": ""}, 422),
        ({"job_description": " " * 25}, 422),
        ({"job_description": "Too short"}, 422),
        ({"job_description": "x" * 20_001}, 422),
        ({"job_title": "x" * 201, "job_description": VALID_DESCRIPTION}, 422),
    ],
)
def test_api_rejects_invalid_request_values(
    payload: dict[str, object],
    expected_status: int,
):
    response = post_job(payload)
    assert response.status_code == expected_status
    assert "detail" in response.json()


def test_validation_error_does_not_echo_submitted_description():
    private_marker = "SYNTHETIC_PRIVATE_MARKER"
    response = post_job(
        {"job_description": private_marker + ("x" * 20_000)}
    )

    assert response.status_code == 422
    assert private_marker not in response.text


def test_optional_job_title_is_validated_and_response_schema_is_consistent():
    request = JobAnalysisRequest(job_description=VALID_DESCRIPTION)
    assert request.job_title is None

    response = post_job({"job_description": VALID_DESCRIPTION})
    body = response.json()
    assert body["job_title"] == "Python Backend Developer"
    assert tuple(body["skills"]) == SKILL_CATEGORIES
    assert set(body["required_skills"]).isdisjoint(body["preferred_skills"])
    assert set(body["required_skills"]).isdisjoint(body["unclassified_skills"])
    assert set(body["preferred_skills"]).isdisjoint(body["unclassified_skills"])


def test_health_endpoint_remains_available_after_job_router_registration():
    async def get_health() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.get("/health")

    response = asyncio.run(get_health())
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_standalone_r_in_required_list_is_classified_as_required():
    result = analyze_job_description(
        "Data analyst\nRequired skills:\n- R\n- SQL\nPreferred skills:\n- Python"
    )

    assert result.required_skills == ["R", "SQL"]
    assert result.preferred_skills == ["Python"]


@pytest.mark.parametrize("heading", ["Bonus skills:", "Optional skills:", "Desirable skills:"])
def test_qualified_preference_headings_classify_bullets_as_preferred(heading: str):
    result = analyze_job_description(
        f"Must-have skills:\n- Kubernetes\n{heading}\n- Prometheus"
    )

    assert result.required_skills == ["Kubernetes"]
    assert result.preferred_skills == ["Prometheus"]
