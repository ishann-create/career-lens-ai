"""Optional AI recommendations layered on the existing match analysis."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app.ai.generation_provider import configured_provider, create_guidance_service, selected_model
from app.ai.groq_service import GroqServiceError
from app.ai.ollama_service import OllamaService, OllamaServiceError
from app.schemas.job import JobAnalysisRequest
from app.schemas.match import EmbeddingMetadata, ExperienceMatch, MatchResponse
from app.schemas.recommendation import OllamaHealthResponse, RecommendationAnalysisResponse
from app.services.matching_engine import analyze_resume_job_match
from app.services.recommendation_service import generate_recommendations
from app.services.resume_parser import ResumeParsingError
from app.services.resume_processor import ResumeUploadError, process_resume_upload
from app.services.skill_gap_analyzer import analyze_skill_gaps
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.dependencies import get_current_user
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)


router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])


def _match_response(result: object, gaps: dict) -> MatchResponse:
    """Convert the same internal match result used by /matches/analyze."""
    data = result.__dict__.copy()
    data["experience"] = ExperienceMatch(required_min_years=result.required_min_years,
                                         required_max_years=result.required_max_years, evaluated=False)
    data["embedding"] = EmbeddingMetadata(model_name=result.model_name, dimension=result.dimension,
                                         resume_chunks=result.resume_chunks, job_chunks=result.job_chunks,
                                         available=result.embedding_available)
    for key in ("required_min_years", "required_max_years", "model_name", "dimension", "resume_chunks", "job_chunks", "embedding_available"):
        data.pop(key, None)
    data["skill_gap_analysis"] = gaps
    return MatchResponse(**data)


@router.get(
    "/health",
    response_model=OllamaHealthResponse,
    dependencies=[Depends(get_current_user)],
)
async def recommendation_health() -> OllamaHealthResponse:
    """Report selected provider readiness without exposing endpoints or secrets."""
    provider = configured_provider()
    try:
        service = OllamaService() if provider == "ollama" else create_guidance_service(external_ai_consent=True)
        if service is None:
            health = {"available": True, "configured_model": "rule-based",
                      "model_available": True, "ready": True}
        elif provider == "groq":
            health = service.health()
        else:
            health = await run_in_threadpool(service.health)
    except (OllamaServiceError, GroqServiceError):
        health = {"available": False, "configured_model": selected_model(True),
                  "model_available": False, "ready": False}
    health["provider"] = provider if provider != "invalid" else "rule_based"
    return OllamaHealthResponse(**health)


@router.post(
    "/analyze",
    response_model=RecommendationAnalysisResponse,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_ip("recommendation_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
        Depends(rate_limit_authenticated_user("recommendation_ip")),
    ],
)
async def analyze_with_recommendations(
    file: Annotated[UploadFile, File(description="PDF or DOCX resume, up to 5 MB")],
    job_description: Annotated[str, Form(min_length=20, max_length=20_000)],
    job_title: Annotated[str | None, Form(max_length=200)] = None,
    external_ai_consent: Annotated[bool, Form()] = False,
) -> RecommendationAnalysisResponse:
    """Reuse one match calculation and optionally enrich it with local Ollama."""
    try:
        job = JobAnalysisRequest(job_title=job_title, job_description=job_description)
    except ValidationError as error:
        details = [{"loc": item.get("loc", ()), "msg": item.get("msg", "Invalid value."), "type": item.get("type", "value_error")} for item in error.errors()]
        raise HTTPException(status_code=422, detail=details) from error
    try:
        resume = await process_resume_upload(file)
    except ResumeUploadError as error:
        raise HTTPException(status_code=error.status_code, detail=str(error)) from error
    except ResumeParsingError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error

    result = await run_in_threadpool(analyze_resume_job_match, resume, job.job_description, job.job_title)
    gaps = await run_in_threadpool(analyze_skill_gaps, result)
    report = _match_response(result, gaps)
    warnings = list(result.warnings)
    if external_ai_consent:
        recommendations = await run_in_threadpool(
            generate_recommendations, result, gaps, external_ai_consent=True
        )
    else:
        recommendations = await run_in_threadpool(generate_recommendations, result, gaps)
    if not recommendations.available:
        fallback_notices = {
            "fallback_rate_limited": "Groq is rate limited; deterministic recommendations are shown. Try again after the provider cooldown.",
            "fallback_timeout": "Groq generation timed out; deterministic recommendations are shown.",
            "fallback_connection_failure": "Groq could not be reached; deterministic recommendations are shown.",
        }
        warnings.append(fallback_notices.get(
            recommendations.validation_status,
            "Groq is selected, but external AI consent was not provided. Deterministic recommendations are shown."
            if configured_provider() == "groq" and not external_ai_consent
            else "Deterministic recommendations are shown because AI generation was unavailable or failed validation.",
        ))
    return RecommendationAnalysisResponse(match_report=report, recommendations=recommendations, warnings=warnings)
