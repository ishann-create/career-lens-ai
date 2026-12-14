"""In-memory PDF validation and text extraction for uploaded resumes."""

from io import BytesIO

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ResumeParsingError(ValueError):
    """Raised when an uploaded PDF cannot be safely read as a resume."""


def extract_resume_text(pdf_bytes: bytes) -> tuple[int, str]:
    """Return the number of pages and combined text from a PDF byte string.

    The PDF is opened from memory and is never written to disk.
    """
    if not pdf_bytes:
        raise ResumeParsingError("The uploaded file is empty.")

    if not pdf_bytes.startswith(b"%PDF-"):
        raise ResumeParsingError("The uploaded file is not a valid PDF.")

    try:
        reader = PdfReader(BytesIO(pdf_bytes), strict=True)
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
            except (PdfReadError, ValueError):
                decrypted = 0
            if not decrypted:
                raise ResumeParsingError(
                    "Password-protected PDFs are not supported."
                )

        page_text = [page.extract_text() or "" for page in reader.pages]
    except ResumeParsingError:
        raise
    except Exception as error:
        raise ResumeParsingError("The PDF is invalid or corrupted.") from error

    extracted_text = "\n".join(text.strip() for text in page_text).strip()
    if not extracted_text:
        raise ResumeParsingError("The PDF contains no extractable text.")

    return len(page_text), extracted_text
