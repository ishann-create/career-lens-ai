"""Resume upload and extraction endpoints."""

from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.services.resume_parser import ResumeParsingError, extract_resume_text

router = APIRouter(prefix="/api/v1/resumes", tags=["resumes"])
MAX_UPLOAD_SIZE = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024
PAYLOAD_TOO_LARGE_STATUS = getattr(
    status,
    "HTTP_413_CONTENT_TOO_LARGE",
    413,
)


class ResumeExtractionResponse(BaseModel):
    """Structured summary returned after extracting a PDF resume."""

    filename: str
    page_count: int
    character_count: int
    word_count: int
    extracted_text: str


@router.post("/extract", response_model=ResumeExtractionResponse)
async def extract_resume(
    file: Annotated[UploadFile, File(description="PDF resume, up to 5 MB")],
) -> ResumeExtractionResponse:
    """Validate an uploaded PDF and return its extracted text and counts."""
    try:
        if file.content_type != "application/pdf":
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Only PDF files are accepted.",
            )

        # Read one byte beyond the limit so oversized uploads are detected
        # without buffering an arbitrarily large request in memory.
        pdf_bytes = bytearray()
        while len(pdf_bytes) <= MAX_UPLOAD_SIZE:
            remaining = MAX_UPLOAD_SIZE + 1 - len(pdf_bytes)
            chunk = await file.read(min(READ_CHUNK_SIZE, remaining))
            if not chunk:
                break
            pdf_bytes.extend(chunk)

        if len(pdf_bytes) > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=PAYLOAD_TOO_LARGE_STATUS,
                detail="The PDF must be no larger than 5 MB.",
            )

        try:
            page_count, extracted_text = extract_resume_text(bytes(pdf_bytes))
        except ResumeParsingError as error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(error),
            ) from error

        return ResumeExtractionResponse(
            filename=file.filename or "upload.pdf",
            page_count=page_count,
            character_count=len(extracted_text),
            word_count=len(extracted_text.split()),
            extracted_text=extracted_text,
        )
    finally:
        await file.close()
