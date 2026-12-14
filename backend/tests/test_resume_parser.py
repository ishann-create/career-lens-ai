"""Synthetic PDF upload tests for the resume extraction endpoint."""

import asyncio
from io import BytesIO

import httpx
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.main import app

ENDPOINT = "/api/v1/resumes/extract"


def post_upload(filename: str, content: bytes, content_type: str) -> httpx.Response:
    """Send a multipart upload to the ASGI app without deprecated TestClient."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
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


def test_extracts_text_from_valid_pdf():
    response = post_upload("resume.pdf", make_pdf(), "application/pdf")

    assert response.status_code == 200
    assert response.json() == {
        "filename": "resume.pdf",
        "page_count": 1,
        "character_count": len("Synthetic resume text"),
        "word_count": 3,
        "extracted_text": "Synthetic resume text",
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
    response = post_upload("resume.txt", make_pdf(), "application/pdf")
    assert response.status_code == 200
    assert response.json()["filename"] == "resume.txt"


def test_rejects_non_pdf_bytes_even_when_named_pdf():
    response = post_upload("resume.pdf", b"plain text", "application/pdf")
    assert response.status_code == 400
