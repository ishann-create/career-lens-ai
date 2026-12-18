"""PDF/DOCX endpoint integration tests without model downloads or inference."""

import asyncio
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DecodedStreamObject, DictionaryObject, NameObject

from app.main import app
from app.services.interview_service import _fallback_response, plan_interview_topics
from workspace_auth import configure_workspace_client


def make_pdf() -> bytes:
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica"),
                             NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)}),
        NameObject("/ProcSet"): ArrayObject([NameObject("/PDF"), NameObject("/Text")]),
    })
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 100 Td (Python FastAPI Git) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def make_docx() -> bytes:
    document = Document()
    document.add_paragraph("Python FastAPI Git")
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def post_interview(filename: str, content: bytes, extra: dict | None = None):
    async def send():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            configure_workspace_client(client)
            form = {"job_description": "Required: Python, FastAPI and PostgreSQL. AWS preferred.",
                    "job_title": "Python Backend Developer", **(extra or {})}
            return await client.post("/api/v1/interviews/generate",
                                     files={"file": (filename, content, "application/octet-stream")},
                                     data=form)
    return asyncio.run(send())


def fake_match():
    return SimpleNamespace(
        job_title="Python Backend Developer", candidate_skills=["Python", "FastAPI"],
        matched_required_skills=["Python", "FastAPI"], missing_required_skills=["PostgreSQL"],
        matched_preferred_skills=[], missing_preferred_skills=["AWS"],
        matched_unclassified_skills=[], unclassified_skills=[],
    )


def fake_gaps():
    return {"high_priority": [{"skill": "PostgreSQL"}], "medium_priority": [{"skill": "AWS"}],
            "review_priority": []}


@pytest.mark.parametrize("filename,content", [("synthetic.pdf", make_pdf()), ("synthetic.docx", make_docx())])
def test_endpoint_supports_pdf_and_docx_and_matches_once(
    monkeypatch,
    authenticated_workspace,
    filename,
    content,
):
    import app.api.interviews as api
    match_calls = []
    gap_calls = []
    generate_calls = []
    monkeypatch.setattr(api, "analyze_resume_job_match", lambda *args: match_calls.append(args) or fake_match())
    monkeypatch.setattr(api, "analyze_skill_gaps", lambda match: gap_calls.append(match) or fake_gaps())

    def fake_generate(match, difficulty, question_count, include_answers, service, gaps):
        generate_calls.append((match, difficulty, question_count, include_answers, gaps))
        topics = plan_interview_topics(match, difficulty, question_count, gaps)
        return _fallback_response(
            topics, match.job_title, difficulty, include_answers, "qwen2.5:1.5b", "test fallback",
        )

    monkeypatch.setattr(api, "generate_interview_questions", fake_generate)
    response = post_interview(filename, content, {"difficulty": "beginner", "question_count": "2", "include_answers": "false"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["difficulty"] == "beginner"
    assert body["requested_questions"] == 2
    assert body["source"] == "rule_based_fallback"
    assert len(match_calls) == len(gap_calls) == len(generate_calls) == 1
    assert generate_calls[0][3] is False


@pytest.mark.parametrize("fields", [{"difficulty": "expert"}, {"question_count": "0"}, {"question_count": "6"}])
def test_endpoint_rejects_invalid_difficulty_and_question_count(
    authenticated_workspace,
    fields,
):
    response = post_interview("synthetic.pdf", make_pdf(), fields)
    assert response.status_code == 422
