"""Multipart recommendation API tests with synthetic PDFs and DOCX files."""

import asyncio
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from docx import Document
from pypdf import PdfWriter

from app.main import app
from app.services.matching_engine import MatchResult
from app.schemas.recommendation import RecommendationsResponse
from workspace_auth import configure_workspace_client


def pdf_bytes():
    stream = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica"), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    page[NameObject("/Resources")][NameObject("/ProcSet")] = ArrayObject([NameObject("/PDF"), NameObject("/Text")])
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 10 100 Td (Python FastAPI Git) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(stream)
    return stream.getvalue()


def docx_bytes():
    document = Document()
    document.add_paragraph("Python FastAPI Git")
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def match_result():
    return MatchResult(
        filename="synthetic_resume.pdf", job_title="Python Backend Developer", overall_score=75.0,
        score_status="complete", scoring_version="v1", candidate_skills=["Python", "FastAPI", "Git"],
        required_skills=["Python", "FastAPI", "PostgreSQL", "Docker"], preferred_skills=["AWS"],
        unclassified_skills=[], matched_required_skills=["Python", "FastAPI"],
        missing_required_skills=["PostgreSQL", "Docker"], matched_preferred_skills=[],
        missing_preferred_skills=["AWS"], matched_unclassified_skills=[], missing_unclassified_skills=[],
        additional_candidate_skills=["Git"], total_matched_unique_skills=2,
        required_skill_coverage=50.0, preferred_skill_coverage=0.0, semantic_similarity=None,
        semantic_component=None, effective_weights={"required": 0.7}, weighted_contributions={"required": 35.0},
        required_min_years=None, required_max_years=None, model_name="fake", dimension=None,
        resume_chunks=None, job_chunks=None, embedding_available=False, warnings=[], disclaimer="Estimated alignment score.",
    )


def response_for(file_tuple):
    async def request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/recommendations/analyze",
                files={"file": file_tuple},
                data={"job_title": "Python Backend Developer", "job_description": "Required: Python, FastAPI, PostgreSQL and Docker. AWS preferred."},
            )
    return asyncio.run(request())


@pytest.mark.parametrize("filename,content", [("synthetic.pdf", pdf_bytes()), ("synthetic.docx", docx_bytes())])
def test_recommendation_endpoint_accepts_pdf_and_docx_without_repeating_match(
    monkeypatch,
    authenticated_workspace,
    filename,
    content,
):
    import app.api.recommendations as api
    calls = []
    monkeypatch.setattr(api, "analyze_resume_job_match", lambda *args: calls.append(args) or match_result())
    monkeypatch.setattr(api, "analyze_skill_gaps", lambda result: {
        "summary": {"total_required_skills": 1, "matched_required_count": 1, "missing_required_count": 2,
                    "total_preferred_skills": 1, "matched_preferred_count": 0, "missing_preferred_count": 1,
                    "unclassified_gap_count": 0, "total_unique_missing_skills": 3,
                    "relevant_strengths_count": 2, "additional_skills_count": 1},
        "high_priority": [], "medium_priority": [], "review_priority": [], "relevant_strengths": [],
        "additional_skills": [], "category_analysis": {}, "suggested_learning_order": [], "limitations": [],
    })
    monkeypatch.setattr(api, "generate_recommendations", lambda result, gaps: RecommendationsResponse(
        available=False, source="rule_based_fallback", model="qwen2.5:1.5b", career_assessment="Fallback.",
        resume_improvements=[], learning_roadmap=[], project_ideas=[], generation_time_seconds=None,
        validation_status="fallback",
    ))
    response = response_for((filename, content, "application/octet-stream"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["match_report"]["overall_score"] == 75.0
    assert body["recommendations"]["source"] == "rule_based_fallback"
    assert len(calls) == 1


def test_health_endpoint_returns_safe_model_status(monkeypatch, authenticated_workspace):
    import app.api.recommendations as api
    class FakeOllama:
        def health(self):
            return {"available": True, "configured_model": "qwen2.5:1.5b", "model_available": True, "ready": True}
    monkeypatch.setattr(api, "OllamaService", FakeOllama)
    async def request():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            configure_workspace_client(client)
            return await client.get("/api/v1/recommendations/health")
    response = asyncio.run(request())
    assert response.status_code == 200
    assert response.json()["ready"] is True
    assert "localhost" not in response.text
