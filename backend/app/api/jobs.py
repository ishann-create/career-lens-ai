"""Endpoints for structured job description analysis."""

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from app.schemas.job import JobAnalysisRequest, JobAnalysisResponse
from app.services.job_analyzer import analyze_job_description


router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])


@router.post("/analyze", response_model=JobAnalysisResponse)
async def analyze_job(payload: JobAnalysisRequest) -> JobAnalysisResponse:
    """Analyze one description without blocking the async server thread."""
    result = await run_in_threadpool(
        analyze_job_description,
        payload.job_description,
        payload.job_title,
    )
    return JobAnalysisResponse.from_analysis_result(result)
