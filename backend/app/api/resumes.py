"""Resume upload and extraction endpoints."""

from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.services.resume_parser import (
    ResumeParsingError,
    extract_docx_text,
    extract_resume_text,
)
from app.services.skill_extractor import extract_skills
from app.services.text_preprocessor import clean_resume_text

router = APIRouter(prefix="/api/v1/resumes", tags=["resumes"])
MAX_UPLOAD_SIZE = 5 * 1024 * 1024
READ_CHUNK_SIZE = 64 * 1024
PAYLOAD_TOO_LARGE_STATUS = getattr(
    status,
    "HTTP_413_CONTENT_TOO_LARGE",
    413,
)


class ResumeExtractionResponse(BaseModel):
    """Structured summary returned after extracting a resume."""

    filename: str
    page_count: int | None
    character_count: int
    word_count: int
    extracted_text: str
    cleaned_text: str
    cleaned_character_count: int
    cleaned_word_count: int
    skills: dict[str, list[str]]
    all_skills: list[str]
    total_skills: int


@router.post("/extract", response_model=ResumeExtractionResponse)
async def extract_resume(
    file: Annotated[
        UploadFile,
        File(description="PDF or DOCX resume, up to 5 MB"),
    ],
) -> ResumeExtractionResponse:
    """Validate an uploaded PDF or DOCX and return extracted text and counts."""
    try:
        filename = file.filename or "upload"
        file_extension = (
            filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        )
        if file_extension not in {"pdf", "docx"}:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Only PDF and DOCX files are accepted.",
            )

        # Read one byte beyond the limit so oversized uploads are detected
        # without buffering an arbitrarily large request in memory.
        document_bytes = bytearray()
        while len(document_bytes) <= MAX_UPLOAD_SIZE:
            remaining = MAX_UPLOAD_SIZE + 1 - len(document_bytes)
            chunk = await file.read(min(READ_CHUNK_SIZE, remaining))
            if not chunk:
                break
            document_bytes.extend(chunk)

        if len(document_bytes) > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=PAYLOAD_TOO_LARGE_STATUS,
                detail="The document must be no larger than 5 MB.",
            )

        try:
            if file_extension == "pdf":
                page_count, extracted_text = extract_resume_text(
                    bytes(document_bytes)
                )
            else:
                page_count = None
                extracted_text = extract_docx_text(bytes(document_bytes))
        except ResumeParsingError as error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(error),
            ) from error

        cleaned_text = clean_resume_text(extracted_text)
        skill_results = extract_skills(cleaned_text)

        return ResumeExtractionResponse(
            filename=filename,
            page_count=page_count,
            character_count=len(extracted_text),
            word_count=len(extracted_text.split()),
            extracted_text=extracted_text,
            cleaned_text=cleaned_text,
            cleaned_character_count=len(cleaned_text),
            cleaned_word_count=len(cleaned_text.split()),
            skills=skill_results["skills"],
            all_skills=skill_results["all_skills"],
            total_skills=skill_results["total_skills"],
        )
    finally:
        await file.close()
