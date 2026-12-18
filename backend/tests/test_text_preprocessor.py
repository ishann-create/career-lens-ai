"""Tests for reusable resume text cleanup."""

import asyncio
from io import BytesIO

import httpx
import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.main import app
from workspace_auth import configure_workspace_client


@pytest.fixture(autouse=True)
def authenticated_upload_context(authenticated_workspace):
    """Run API tests with real synthetic authentication and CSRF checks."""
from app.services.text_preprocessor import clean_resume_text


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("  Python   developer  ", "Python developer"),
        ("Python\tdeveloper\t", "Python developer"),
        ("\n\nFirst line\n\n\nSecond line\n\n", "First line\n\nSecond line"),
        ("", ""),
        (" \t\r\n  ", ""),
        ("Cafe\u0301", "Caf\u00e9"),
        ("Python\u00a0developer", "Python developer"),
        (
            "\u2022 Python\n  \u25e6 FastAPI\n\u25aa PostgreSQL",
            "- Python\n- FastAPI\n- PostgreSQL",
        ),
        ("First\r\nSecond\rThird", "First\nSecond\nThird"),
        ("Python 3.12, C++ and C#", "Python 3.12, C++ and C#"),
        (
            ".NET, Node.js, React.js, Next.js, CI/CD and REST APIs",
            ".NET, Node.js, React.js, Next.js, CI/CD and REST APIs",
        ),
        ("Math: x ≥ 2 ± 1", "Math: x ≥ 2 ± 1"),
        ("Contact: jane@example.com", "Contact: jane@example.com"),
        ("Website: https://example.com/path", "Website: https://example.com/path"),
        ("Experience: 2021 - 2024", "Experience: 2021 - 2024"),
        ("Improved performance by 25%", "Improved performance by 25%"),
        ("Phone: +1 (555) 123-4567", "Phone: +1 (555) 123-4567"),
        ("English and \u0939\u093f\u0928\u094d\u0926\u0940", "English and \u0939\u093f\u0928\u094d\u0926\u0940"),
        ("Build  REST APIs  : reliable", "Build REST APIs: reliable"),
        ("Name\x00\x01: Ada", "Name: Ada"),
    ],
)
def test_clean_resume_text(source: str, expected: str):
    assert clean_resume_text(source) == expected


def test_cleaning_is_idempotent():
    source = "  \u2022 Python\t3.12  \r\n\r\nEmail : jane@example.com  "
    cleaned_text = clean_resume_text(source)

    assert clean_resume_text(cleaned_text) == cleaned_text


def make_pdf(text: str) -> bytes:
    """Create a one-page PDF with a declared standard font for API tests."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            ),
            NameObject("/ProcSet"): ArrayObject(
                [NameObject("/PDF"), NameObject("/Text")]
            ),
        }
    )
    page[NameObject("/Contents")] = writer._add_object(DecodedStreamObject())
    stream = page["/Contents"].get_object()
    pdf_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 10 100 Td ({pdf_text}) Tj ET".encode())

    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def post_resume(filename: str, content: bytes, content_type: str) -> httpx.Response:
    """Send an in-memory upload to the FastAPI application."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/resumes/extract",
                files={"file": (filename, content, content_type)},
            )

    return asyncio.run(send_request())


def test_pdf_response_includes_clean_text_and_preserves_raw_text():
    raw_text = "Python   developer"
    response = post_resume("resume.pdf", make_pdf(raw_text), "application/pdf")

    assert response.status_code == 200
    body = response.json()
    assert body["extracted_text"] == raw_text
    assert body["cleaned_text"] == "Python developer"
    assert body["cleaned_character_count"] == len("Python developer")
    assert body["cleaned_word_count"] == 2


def test_docx_response_includes_clean_text_and_preserves_raw_text():
    document = Document()
    document.add_paragraph("Python   developer")
    output = BytesIO()
    document.save(output)
    content_type = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )

    response = post_resume("resume.docx", output.getvalue(), content_type)

    assert response.status_code == 200
    body = response.json()
    assert body["page_count"] is None
    assert body["extracted_text"] == "Python   developer"
    assert body["cleaned_text"] == "Python developer"
    assert body["cleaned_character_count"] == len("Python developer")
    assert body["cleaned_word_count"] == 2
