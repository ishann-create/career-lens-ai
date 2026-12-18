"""Resume upload and extraction endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.services.resume_parser import ResumeParsingError
from app.services.resume_processor import ResumeUploadError, process_resume_upload
from app.services.skill_extractor import extract_skills
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)

router = APIRouter(prefix="/api/v1/resumes", tags=["resumes"])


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


@router.post(
    "/extract",
    response_model=ResumeExtractionResponse,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
async def extract_resume(
    file: Annotated[
        UploadFile,
        File(description="PDF or DOCX resume, up to 5 MB"),
    ],
) -> ResumeExtractionResponse:
    """Validate an uploaded PDF or DOCX and return extracted text and counts."""
    try:
        resume = await process_resume_upload(file)
    except ResumeUploadError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail=str(error),
        ) from error
    except ResumeParsingError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    skill_results = extract_skills(resume.cleaned_text)

    return ResumeExtractionResponse(
        filename=resume.filename,
        page_count=resume.page_count,
        character_count=len(resume.extracted_text),
        word_count=len(resume.extracted_text.split()),
        extracted_text=resume.extracted_text,
        cleaned_text=resume.cleaned_text,
        cleaned_character_count=len(resume.cleaned_text),
        cleaned_word_count=len(resume.cleaned_text.split()),
        skills=skill_results["skills"],
        all_skills=skill_results["all_skills"],
        total_skills=skill_results["total_skills"],
    )
