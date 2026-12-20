"""Multipart resume and job-description matching endpoint."""
from typing import Annotated
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from app.models import User
from app.repositories.analysis_types import ResumeMetadataInput
from app.schemas.job import JobAnalysisRequest
from app.schemas.match import (
    EmbeddingMetadata,
    ExperienceMatch,
    MatchAnalysisResponse,
    SavedAnalysisMetadata,
)
from app.services.job_search import BOARDS, search_jobs
from app.services.matching_engine import analyze_resume_job_match
from app.services.skill_gap_analyzer import analyze_skill_gaps
from app.services.resume_parser import ResumeParsingError
from app.services.resume_processor import ResumeUploadError, process_resume_upload
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.dependencies import get_authenticated_db, get_current_user
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)
from app.services.analysis_persistence_service import (
    AnalysisDatabaseUnavailable,
    AnalysisPersistenceError,
    persist_analysis,
)

router = APIRouter(prefix="/api/v1/matches", tags=["matches"])

@router.post(
    "/analyze",
    response_model=MatchAnalysisResponse,
    response_model_exclude_unset=True,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
async def analyze_match(
    file: Annotated[UploadFile, File(description="PDF or DOCX resume, up to 5 MB")],
    job_description: Annotated[str, Form(min_length=20, max_length=20_000)],
    job_title: Annotated[str | None, Form(max_length=200)] = None,
    save_analysis: Annotated[bool, Form()] = False,
    job_ai_consent: Annotated[bool, Form()] = False,
    current_user: User = Depends(get_current_user),
    session: Session | None = Depends(get_authenticated_db),
) -> MatchAnalysisResponse:
    """Analyze uploaded resume against one validated job description."""
    try:
        job = JobAnalysisRequest(job_title=job_title, job_description=job_description)
    except ValidationError as error:
        details = [
            {
                "loc": item.get("loc", ()),
                "msg": item.get("msg", "Invalid value."),
                "type": item.get("type", "value_error"),
            }
            for item in error.errors()
        ]
        raise HTTPException(status_code=422, detail=details) from error
    try:
        resume = await process_resume_upload(file)
    except ResumeUploadError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    except ResumeParsingError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    result = await run_in_threadpool(
        analyze_resume_job_match,
        resume,
        job.job_description,
        job.job_title,
        **({"job_ai_consent": True} if job_ai_consent else {}),
    )
    data = result.__dict__.copy()
    data["experience"] = ExperienceMatch(
        required_min_years=result.required_min_years,
        required_max_years=result.required_max_years,
        evaluated=False,
    )
    data["embedding"] = EmbeddingMetadata(
        model_name=result.model_name,
        dimension=result.dimension,
        resume_chunks=result.resume_chunks,
        job_chunks=result.job_chunks,
        available=result.embedding_available,
    )
    for key in (
        "required_min_years",
        "required_max_years",
        "model_name",
        "dimension",
        "resume_chunks",
        "job_chunks",
        "embedding_available",
    ):
        data.pop(key, None)
    data["skill_gap_analysis"] = analyze_skill_gaps(result)
    response = MatchAnalysisResponse(**data)
    if not save_analysis:
        return response

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Analysis persistence is temporarily unavailable.",
        )
    if resume.file_type is None or resume.file_size_bytes is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The analysis could not be saved.",
        )

    try:
        resume_metadata = ResumeMetadataInput(
            file_type=resume.file_type,
            file_size_bytes=resume.file_size_bytes,
            page_count=resume.page_count,
            word_count=len(resume.extracted_text.split()),
        )
    except ValidationError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The analysis could not be saved.",
        ) from None

    try:
        saved = await run_in_threadpool(
            persist_analysis,
            session,
            owner_id=current_user.id,
            resume_metadata=resume_metadata,
            match_report=response,
        )
    except AnalysisPersistenceError as error:
        unavailable = isinstance(error, AnalysisDatabaseUnavailable)
        raise HTTPException(
            status_code=(
                status.HTTP_503_SERVICE_UNAVAILABLE
                if unavailable
                else status.HTTP_500_INTERNAL_SERVER_ERROR
            ),
            detail=(
                "Analysis persistence is temporarily unavailable."
                if unavailable
                else "The analysis could not be saved."
            ),
        ) from None

    return response.model_copy(
        update={
            "saved_analysis": SavedAnalysisMetadata(
                id=saved.analysis_id,
                created_at=saved.created_at,
            )
        }
    )


@router.post(
    "/jobs",
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
async def find_jobs(
    file: Annotated[UploadFile, File()],
    location: Annotated[str, Form(max_length=100)] = "",
):
    """Rank open positions by shared skills without saving the resume."""
    try:
        resume = await process_resume_upload(file)
    except ResumeUploadError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    except ResumeParsingError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    result = await run_in_threadpool(search_jobs, resume.cleaned_text, location)
    if result["unavailable"] and not result["items"] and len(result["unavailable"]) == len(BOARDS):
        raise HTTPException(status_code=503, detail="Job boards unavailable. Try again later.")
    return result
