"""API endpoint for personalized interview preparation questions."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.schemas.interview import InterviewResponse
from app.schemas.job import JobAnalysisRequest
from app.services.interview_service import generate_interview_questions
from app.services.matching_engine import analyze_resume_job_match
from app.services.resume_parser import ResumeParsingError
from app.services.resume_processor import ResumeUploadError, process_resume_upload
from app.services.skill_gap_analyzer import analyze_skill_gaps
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.rate_limit_dependencies import rate_limit_authenticated_user, rate_limit_ip


router = APIRouter(prefix="/api/v1/interviews", tags=["interviews"])


@router.post(
    "/generate",
    response_model=InterviewResponse,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_ip("interview_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
        Depends(rate_limit_authenticated_user("interview_ip")),
    ],
)
async def generate_interview(
    file: Annotated[UploadFile, File(description="PDF or DOCX resume, up to 5 MB")],
    job_description: Annotated[str, Form(min_length=20, max_length=20_000)],
    job_title: Annotated[str | None, Form(max_length=200)] = None,
    difficulty: Annotated[Literal["beginner", "intermediate", "advanced"], Form()] = "intermediate",
    question_count: Annotated[int, Form(ge=1, le=5)] = 3,
    include_answers: Annotated[bool, Form()] = True,
    external_ai_consent: Annotated[bool, Form()] = False,
) -> InterviewResponse:
    """Parse and match one resume once, then generate bounded interview practice."""
    try:
        job = JobAnalysisRequest(job_title=job_title, job_description=job_description)
    except ValidationError as error:
        details = [
            {"loc": item.get("loc", ()), "msg": item.get("msg", "Invalid value."),
             "type": item.get("type", "value_error")}
            for item in error.errors()
        ]
        raise HTTPException(status_code=422, detail=details) from error

    try:
        resume = await process_resume_upload(file)
    except ResumeUploadError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    except ResumeParsingError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error

    match = await run_in_threadpool(
        analyze_resume_job_match, resume, job.job_description, job.job_title
    )
    gaps = await run_in_threadpool(analyze_skill_gaps, match)
    if external_ai_consent:
        return await run_in_threadpool(
            generate_interview_questions,
            match, difficulty, question_count, include_answers, None, gaps,
            external_ai_consent=True,
        )
    return await run_in_threadpool(
        generate_interview_questions, match, difficulty, question_count, include_answers, None, gaps
    )
