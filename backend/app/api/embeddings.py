"""API endpoint for private, in-memory resume embedding analysis."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.ai.embedding_service import (
    EmbeddingGenerationError,
    EmbeddingInputTooLong,
    EmbeddingModelUnavailable,
    EmbeddingTokenizerError,
    get_embedding_settings,
    generate_document_embedding,
)
from app.services.resume_parser import ResumeParsingError
from app.services.resume_processor import ResumeUploadError, process_resume_upload
from app.security.csrf_dependencies import require_authenticated_csrf
from app.security.rate_limit_dependencies import (
    rate_limit_authenticated_user,
    rate_limit_ip,
)


router = APIRouter(prefix="/api/v1/embeddings", tags=["embeddings"])
PAYLOAD_TOO_LARGE_STATUS = getattr(status, "HTTP_413_CONTENT_TOO_LARGE", 413)


class EmbeddingAnalysisResponse(BaseModel):
    """Safe summary of embedding analysis without exposing vector contents."""

    filename: str
    model_name: str
    embedding_dimension: int
    total_chunks: int
    total_tokens: int
    normalized: bool
    device: str
    status: Literal["success"]


@router.post(
    "/analyze",
    response_model=EmbeddingAnalysisResponse,
    dependencies=[
        Depends(require_authenticated_csrf),
        Depends(rate_limit_ip("resume_ip")),
        Depends(rate_limit_authenticated_user("resume_ip")),
    ],
)
async def analyze_resume_embedding(
    file: Annotated[
        UploadFile,
        File(description="PDF or DOCX resume, up to 5 MB"),
    ],
) -> EmbeddingAnalysisResponse:
    """Extract and embed a PDF or DOCX resume without returning its vectors."""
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

    try:
        settings = get_embedding_settings()
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedding service configuration is invalid.",
        ) from error

    try:
        result = await run_in_threadpool(
            generate_document_embedding,
            resume.cleaned_text,
            settings=settings,
        )
    except EmbeddingInputTooLong as error:
        raise HTTPException(
            status_code=PAYLOAD_TOO_LARGE_STATUS,
            detail=str(error),
        ) from error
    except (EmbeddingModelUnavailable, EmbeddingTokenizerError) as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(error),
        ) from error
    except EmbeddingGenerationError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(error),
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedding analysis failed.",
        ) from error

    return EmbeddingAnalysisResponse(
        filename=resume.filename,
        model_name=result.model_name,
        embedding_dimension=result.embedding_dimension,
        total_chunks=result.chunk_count,
        total_tokens=result.original_token_count,
        normalized=result.normalized,
        device=result.device,
        status="success",
    )
