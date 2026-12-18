"""Synthetic PDF upload tests for the resume extraction endpoint."""

import asyncio
from io import BytesIO

import httpx
import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.main import app
from workspace_auth import configure_workspace_client

ENDPOINT = "/api/v1/resumes/extract"


@pytest.fixture(autouse=True)
def authenticated_upload_context(authenticated_workspace):
    """Exercise upload behavior after real synthetic auth and CSRF checks."""


def post_upload(filename: str, content: bytes, content_type: str) -> httpx.Response:
    """Send a multipart upload to the ASGI app without deprecated TestClient."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            configure_workspace_client(client)
            return await client.post(
                ENDPOINT,
                files={"file": (filename, content, content_type)},
            )

    return asyncio.run(send_request())


def make_pdf(text: str | None = "Synthetic resume text") -> bytes:
    """Build a small PDF fixture in memory without using a real resume."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    if text is not None:
        # A basic text content stream keeps test documents self-contained.
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        fonts = DictionaryObject(
            {NameObject("/F1"): writer._add_object(font)}
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): fonts}
        )
        page[NameObject("/Contents")] = writer._add_object(DecodedStreamObject())
        stream = page["/Contents"].get_object()
        safe_text = (
            text.replace("\\", "\\\\")
            .replace("(", "\\(")
            .replace(")", "\\)")
        )
        stream.set_data(f"BT /F1 12 Tf 10 100 Td ({safe_text}) Tj ET".encode())
        page["/Resources"][NameObject("/ProcSet")] = ArrayObject(
            [NameObject("/PDF"), NameObject("/Text")]
        )

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def make_docx(paragraphs: list[str] | None = None) -> bytes:
    """Build a synthetic DOCX document entirely in memory."""
    document = Document()
    for paragraph in paragraphs or []:
        document.add_paragraph(paragraph)

    output = BytesIO()
    document.save(output)
    return output.getvalue()


def post_docx(content: bytes, filename: str = "resume.docx") -> httpx.Response:
    """Upload synthetic DOCX bytes to the resume extraction endpoint."""
    return post_upload(
        filename,
        content,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def test_extracts_text_from_valid_pdf():
    response = post_upload("resume.pdf", make_pdf(), "application/pdf")

    assert response.status_code == 200
    assert response.json() == {
        "filename": "resume.pdf",
        "page_count": 1,
        "character_count": len("Synthetic resume text"),
        "word_count": 3,
        "extracted_text": "Synthetic resume text",
        "cleaned_text": "Synthetic resume text",
        "cleaned_character_count": len("Synthetic resume text"),
        "cleaned_word_count": 3,
        "skills": {category: [] for category in (
            "programming_languages", "frontend", "backend", "databases",
            "cloud", "devops", "ai_ml", "data_science", "tools",
            "mobile_development", "testing", "operating_systems",
        )},
        "all_skills": [],
        "total_skills": 0,
    }


def test_rejects_non_pdf_content_type():
    response = post_upload("resume.txt", b"not a PDF", "text/plain")
    assert response.status_code == 415


def test_rejects_empty_file():
    response = post_upload("resume.pdf", b"", "application/pdf")
    assert response.status_code == 400


def test_rejects_upload_over_five_megabytes():
    oversized_pdf = b"%PDF-1.7\n" + b"x" * (5 * 1024 * 1024)
    response = post_upload("large.pdf", oversized_pdf, "application/pdf")
    assert response.status_code == 413


def test_rejects_corrupted_pdf():
    response = post_upload(
        "broken.pdf", b"%PDF-1.7\nnot a valid document", "application/pdf"
    )
    assert response.status_code == 400


def test_rejects_encrypted_pdf():
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.encrypt("test-password")
    output = BytesIO()
    writer.write(output)

    response = post_upload("encrypted.pdf", output.getvalue(), "application/pdf")
    assert response.status_code == 400
    assert "Password-protected" in response.json()["detail"]


def test_rejects_pdf_without_extractable_text():
    response = post_upload("image-only.pdf", make_pdf(None), "application/pdf")
    assert response.status_code == 400
    assert "no extractable text" in response.json()["detail"]


def test_rejects_pdf_content_with_wrong_filename_extension():
    response = post_upload(
        "resume.txt",
        make_pdf(),
        "application/pdf"
    )

    assert response.status_code == 415
    assert "detail" in response.json()
    assert response.json()["detail"]


def test_rejects_non_pdf_bytes_even_when_named_pdf():
    response = post_upload("resume.pdf", b"plain text", "application/pdf")
    assert response.status_code == 400


def test_extracts_docx_paragraphs_and_returns_null_page_count():
    response = post_docx(make_docx(["Synthetic resume", "Second paragraph"]))

    assert response.status_code == 200
    assert response.json() == {
        "filename": "resume.docx",
        "page_count": None,
        "character_count": len("Synthetic resume\nSecond paragraph"),
        "word_count": 4,
        "extracted_text": "Synthetic resume\nSecond paragraph",
        "cleaned_text": "Synthetic resume\nSecond paragraph",
        "cleaned_character_count": len("Synthetic resume\nSecond paragraph"),
        "cleaned_word_count": 4,
        "skills": {category: [] for category in (
            "programming_languages", "frontend", "backend", "databases",
            "cloud", "devops", "ai_ml", "data_science", "tools",
            "mobile_development", "testing", "operating_systems",
        )},
        "all_skills": [],
        "total_skills": 0,
    }


def test_extracts_docx_table_cells():
    document = Document()
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Python"
    table.cell(0, 1).text = "Advanced"
    table.cell(1, 0).text = "SQL"
    table.cell(1, 1).text = "Intermediate"
    output = BytesIO()
    document.save(output)

    response = post_docx(output.getvalue())

    assert response.status_code == 200
    assert response.json()["extracted_text"] == (
        "Python | Advanced\nSQL | Intermediate"
    )


def test_extracts_docx_headings_bullets_headers_and_footers():
    document = Document()
    document.add_heading("Professional Experience", level=1)
    document.add_paragraph("Engineer at Example Company")
    document.add_paragraph("Designed reliable APIs", style="List Bullet")
    document.add_section(WD_SECTION.NEW_PAGE)
    document.add_heading("Education", level=1)
    document.add_paragraph("Bachelor of Science")
    document.sections[0].header.paragraphs[0].text = "Synthetic Candidate"
    document.sections[0].footer.paragraphs[0].text = "Contact details"
    output = BytesIO()
    document.save(output)

    response = post_docx(output.getvalue())

    assert response.status_code == 200
    extracted_text = response.json()["extracted_text"]
    assert "Professional Experience" in extracted_text
    assert "Engineer at Example Company" in extracted_text
    assert "Designed reliable APIs" in extracted_text
    assert "Education" in extracted_text
    assert "Bachelor of Science" in extracted_text
    assert "Synthetic Candidate" in extracted_text
    assert "Contact details" in extracted_text


def test_rejects_empty_docx_upload():
    response = post_docx(b"")
    assert response.status_code == 400


def test_rejects_corrupted_docx():
    response = post_docx(b"PK\x03\x04not a complete DOCX archive")
    assert response.status_code == 400


def test_rejects_password_protected_docx_container():
    encrypted_office_signature = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    response = post_docx(encrypted_office_signature + b"encrypted package")

    assert response.status_code == 400
    assert "Password-protected" in response.json()["detail"]


def test_rejects_empty_docx_document():
    response = post_docx(make_docx())
    assert response.status_code == 400
    assert "no readable text" in response.json()["detail"]


def test_rejects_docx_with_incorrect_extension():
    response = post_docx(make_docx(["Resume content"]), "resume.pdf")
    assert response.status_code == 400


def test_rejects_non_docx_content_disguised_as_docx():
    response = post_docx(b"This is plain text, not a DOCX package")
    assert response.status_code == 400


def test_rejects_oversized_docx_upload():
    oversized_docx = b"PK\x03\x04" + b"x" * (5 * 1024 * 1024)
    response = post_docx(oversized_docx)
    assert response.status_code == 413


def test_rejects_legacy_doc_extension():
    response = post_upload("resume.doc", b"legacy Word file", "application/msword")
    assert response.status_code == 415


def test_rejects_pdf_content_disguised_as_docx():
    response = post_docx(make_pdf())
    assert response.status_code == 400
