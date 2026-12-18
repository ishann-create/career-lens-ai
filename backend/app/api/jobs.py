"""Endpoints for structured job description analysis."""

from fastapi import APIRouter, Depends
from starlette.concurrency import run_in_threadpool

from app.schemas.job import JobAnalysisRequest, JobAnalysisResponse
from app.services.job_analyzer import analyze_job_description
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)


router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.post(
    "/analyze",
    response_model=JobAnalysisResponse,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
async def analyze_job(payload: JobAnalysisRequest) -> JobAnalysisResponse:
    """Analyze one description without blocking the async server thread."""
    result = await run_in_threadpool(
        analyze_job_description,
        payload.job_description,
        payload.job_title,
    )
    return JobAnalysisResponse.from_analysis_result(result)
