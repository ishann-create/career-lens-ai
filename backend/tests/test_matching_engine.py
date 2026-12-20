"""Focused tests for skill matching and API privacy boundaries."""
from types import SimpleNamespace
from unittest.mock import patch
import pytest
from app.ai import embedding_service
from app.ai.embedding_service import EmbeddingSettings
from test_resume_parser import make_pdf
from fastapi.testclient import TestClient
from app.main import app
from app.services.matching_engine import analyze_resume_job_match
from app.services import matching_engine
from app.services.resume_processor import ProcessedResume
from workspace_auth import configure_workspace_client


@pytest.fixture(autouse=True)
def authenticated_matching_context(authenticated_workspace):
    """Give matching API coverage a real synthetic auth/CSRF context."""

def fake_job(description, title=None):
    return SimpleNamespace(job_title=title or "Python Developer", required_skills=["Python", "PostgreSQL"],
        preferred_skills=["Docker"], unclassified_skills=["Git"], experience_min=2.0, experience_max=4.0,
        embedding_model_name="fake", embedding_result=None)

def test_set_matching_covers_missing_and_additional_skills():
    resume=ProcessedResume("resume.docx",None,"raw","Python Docker React")
    with patch("app.services.matching_engine.analyze_job_description", fake_job):
        result=analyze_resume_job_match(resume,"A sufficiently long job description here.")
    assert result.matched_required_skills == ["Python"]
    assert result.missing_required_skills == ["PostgreSQL"]
    assert result.matched_preferred_skills == ["Docker"]
    assert result.additional_candidate_skills == ["React"]
    assert result.required_skill_coverage == 50.0
    assert result.score_status == "partial"

def test_api_accepts_multipart_and_does_not_return_resume_text():
    with TestClient(app) as client:
        configure_workspace_client(client)
        response=client.post("/api/v1/matches/analyze", files={"file":("resume.pdf",make_pdf("Python PostgreSQL Docker"),"application/pdf")},
            data={"job_description":"Required skills: Python, PostgreSQL. Preferred: Docker."})
    assert response.status_code == 200
    payload=response.json()
    assert payload["filename"] == "resume.pdf"
    assert "candidate_skills" in payload
    assert "extracted_text" not in payload
    assert "embedding" in payload and "available" in payload["embedding"]

def test_no_classified_requirements_does_not_create_overall_score():
    resume=ProcessedResume("resume.docx",None,"raw","Python")
    job=fake_job(None); job.required_skills=[]; job.preferred_skills=[]; job.unclassified_skills=["Python"]
    with patch("app.services.matching_engine.analyze_job_description", return_value=job):
        result=analyze_resume_job_match(resume,"A sufficiently long job description here.")
    assert result.overall_score is None
    assert result.score_status == "insufficient_requirements"


def test_accuracy_demo_skill_classification_matches_inline_and_multiline_headings(monkeypatch):
    """Both supported heading layouts keep the same required/preferred sets."""
    from app.services.resume_processor import ProcessedResume
    from app.services.text_preprocessor import clean_resume_text

    def fake_embedding(text, *, settings=None):
        return SimpleNamespace(
            document_embedding=[1.0, 0.0],
            embedding_dimension=2,
            chunk_count=1,
            original_token_count=len(text.split()),
            model_name=settings.model_name if settings else "test-model",
            device="cpu",
            normalized=True,
        )

    monkeypatch.setattr(embedding_service, "get_embedding_settings", lambda: EmbeddingSettings())
    monkeypatch.setattr(embedding_service, "generate_document_embedding", fake_embedding)
    monkeypatch.setattr(matching_engine, "generate_document_embedding", fake_embedding)

    resume_text = (
        "Frontend developer skills: HTML, CSS, JavaScript, React, TypeScript, and Git. "
        "Developed responsive web applications and integrated backend APIs."
    )
    resume = ProcessedResume(
        "synthetic_frontend_resume.txt",
        None,
        resume_text,
        clean_resume_text(resume_text),
    )
    inline = (
        "Required skills: HTML, CSS, JavaScript, React, TypeScript, Git, Docker, Python.\n"
        "Preferred skills: AWS, PostgreSQL, GraphQL, Redux."
    )
    multiline = (
        "Required skills:\n- HTML\n- CSS\n- JavaScript\n- React\n- TypeScript\n"
        "- Git\n- Docker\n- Python\nPreferred skills:\n- AWS\n- PostgreSQL\n"
        "- GraphQL\n- Redux"
    )

    inline_result = analyze_resume_job_match(resume, inline, "Frontend Developer")
    multiline_result = analyze_resume_job_match(resume, multiline, "Frontend Developer")

    expected_required = ["CSS", "Docker", "HTML", "JavaScript", "Python", "React", "TypeScript", "Git"]
    expected_preferred = ["AWS", "GraphQL", "PostgreSQL", "Redux"]
    assert inline_result.required_skills == multiline_result.required_skills
    assert inline_result.preferred_skills == multiline_result.preferred_skills
    assert set(inline_result.required_skills) == set(expected_required)
    assert set(inline_result.preferred_skills) == set(expected_preferred)
    assert inline_result.required_skill_coverage == multiline_result.required_skill_coverage == 75.0
    assert inline_result.preferred_skill_coverage == multiline_result.preferred_skill_coverage == 0.0
    assert set(inline_result.matched_required_skills) == {"CSS", "HTML", "JavaScript", "React", "TypeScript", "Git"}
    assert set(inline_result.missing_required_skills) == {"Docker", "Python"}
    assert inline_result.matched_preferred_skills == []
    assert set(inline_result.missing_preferred_skills) == set(expected_preferred)


