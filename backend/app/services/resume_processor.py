"""Shared in-memory upload validation and resume text preparation."""

from dataclasses import dataclass
from typing import Protocol

from app.services.resume_parser import (
    ResumeParsingError,
    extract_docx_text,
    extract_resume_text,
)
from app.services.text_preprocessor import clean_resume_text


MAX_UPLOAD_SIZE = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024


class UploadedResume(Protocol):
    """Small interface implemented by FastAPI's uploaded file object."""

    filename: str | None

    async def read(self, size: int = -1) -> bytes: ...

    async def close(self) -> None: ...


class ResumeUploadError(ValueError):
    """Upload validation error with an HTTP status suitable for API mapping."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code


@dataclass(frozen=True)
class ProcessedResume:
    """Parsed resume text, with original and cleaned forms kept separately."""

    filename: str
    page_count: int | None
    extracted_text: str
    cleaned_text: str
    file_type: str | None = None
    file_size_bytes: int | None = None


async def process_resume_upload(file: UploadedResume) -> ProcessedResume:
    """Validate, parse, and clean one PDF or DOCX upload in memory.

    The uploaded file is always closed. Its bytes and text are never written
    to permanent storage.
    """
    try:
        filename = file.filename or "upload"
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension not in {"pdf", "docx"}:
            raise ResumeUploadError(415, "Only PDF and DOCX files are accepted.")

        document_bytes = bytearray()
        while len(document_bytes) <= MAX_UPLOAD_SIZE:
            remaining = MAX_UPLOAD_SIZE + 1 - len(document_bytes)
            chunk = await file.read(min(READ_CHUNK_SIZE, remaining))
            if not chunk:
                break
            document_bytes.extend(chunk)

        if len(document_bytes) > MAX_UPLOAD_SIZE:
            raise ResumeUploadError(413, "The document must be no larger than 5 MB.")

        if extension == "pdf":
            page_count, extracted_text = extract_resume_text(bytes(document_bytes))
        else:
            page_count = None
            extracted_text = extract_docx_text(bytes(document_bytes))

        return ProcessedResume(
            filename=filename,
            page_count=page_count,
            extracted_text=extracted_text,
            cleaned_text=clean_resume_text(extracted_text),
            file_type=extension,
            file_size_bytes=len(document_bytes),
        )
    except ResumeParsingError:
        raise
    finally:
        await file.close()
