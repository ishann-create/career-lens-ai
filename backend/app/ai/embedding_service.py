"""Cached Hugging Face embeddings for cleaned resume or job-description text."""

import os
import threading
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np

from app.services.text_chunker import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_OVERLAP,
    MODEL_MAX_SEQUENCE_LENGTH,
    MODEL_NAME,
    TextChunk,
    TokenizerOffsetMappingError,
    chunk_text,
    count_tokens,
    get_tokenizer,
)


EXPECTED_EMBEDDING_DIMENSION = 384
DEFAULT_BATCH_SIZE = 16
DEFAULT_MAX_DOCUMENT_TOKENS = 20_000


class EmbeddingServiceError(RuntimeError):
    """Base class for safe, user-facing embedding service failures."""


class EmbeddingModelUnavailable(EmbeddingServiceError):
    """Raised when the configured model cannot be loaded."""


class EmbeddingTokenizerError(EmbeddingServiceError):
    """Raised when tokenization fails or the tokenizer is incompatible."""


class EmbeddingGenerationError(EmbeddingServiceError):
    """Raised when the model returns invalid or unusable vectors."""


class EmbeddingInputTooLong(EmbeddingServiceError):
    """Raised when input exceeds a configured document token limit."""


@dataclass(frozen=True)
class EmbeddingSettings:
    """Runtime settings for model loading and bounded document processing."""

    model_name: str = MODEL_NAME
    device: str = "cpu"
    batch_size: int = DEFAULT_BATCH_SIZE
    local_files_only: bool = True
    max_sequence_length: int = MODEL_MAX_SEQUENCE_LENGTH
    max_document_tokens: int = DEFAULT_MAX_DOCUMENT_TOKENS
    chunk_size: int = DEFAULT_CHUNK_SIZE
    chunk_overlap: int = DEFAULT_OVERLAP


@dataclass(frozen=True)
class DocumentEmbeddingResult:
    """Embeddings and metadata retained inside the backend process."""

    chunk_embeddings: np.ndarray
    document_embedding: np.ndarray
    chunk_count: int
    original_token_count: int
    embedding_dimension: int
    model_name: str
    device: str
    normalized: bool


_MODEL_CACHE: dict[tuple[str, str, bool, int], Any] = {}
_MODEL_LOAD_LOCK = threading.Lock()
_INFERENCE_LOCK = threading.Lock()


def get_embedding_settings() -> EmbeddingSettings:
    """Read embedding configuration from environment variables."""
    model_name = os.getenv("EMBEDDING_MODEL_NAME", MODEL_NAME).strip()
    device = os.getenv("EMBEDDING_DEVICE", "cpu").strip()
    batch_size = _read_positive_integer("EMBEDDING_BATCH_SIZE", DEFAULT_BATCH_SIZE)
    max_document_tokens = _read_positive_integer(
        "EMBEDDING_MAX_DOCUMENT_TOKENS",
        DEFAULT_MAX_DOCUMENT_TOKENS,
    )
    local_files_only = _read_boolean("EMBEDDING_LOCAL_FILES_ONLY", default=True)

    if not model_name:
        raise ValueError("EMBEDDING_MODEL_NAME cannot be empty.")
    if not device:
        raise ValueError("EMBEDDING_DEVICE cannot be empty.")

    return EmbeddingSettings(
        model_name=model_name,
        device=device,
        batch_size=batch_size,
        local_files_only=local_files_only,
        max_document_tokens=max_document_tokens,
    )


def _read_positive_integer(variable_name: str, default: int) -> int:
    """Read a positive integer environment setting with a clear error."""
    raw_value = os.getenv(variable_name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as error:
        raise ValueError(f"{variable_name} must be a whole number.") from error
    if value <= 0:
        raise ValueError(f"{variable_name} must be greater than zero.")
    return value


def _read_boolean(variable_name: str, default: bool) -> bool:
    """Read a common true/false environment value."""
    raw_value = os.getenv(variable_name)
    if raw_value is None:
        return default
    normalized_value = raw_value.strip().lower()
    if normalized_value in {"1", "true", "yes", "on"}:
        return True
    if normalized_value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{variable_name} must be true or false.")


def _model_cache_key(settings: EmbeddingSettings) -> tuple[str, str, bool, int]:
    """Return settings that determine the loaded model instance."""
    return (
        settings.model_name,
        settings.device,
        settings.local_files_only,
        settings.max_sequence_length,
    )


def _read_embedding_dimension(model: Any) -> int:
    """Read the model dimension using the current API with legacy fallback."""
    dimension_method = getattr(model, "get_embedding_dimension", None)
    if not callable(dimension_method):
        dimension_method = getattr(model, "get_sentence_embedding_dimension", None)

    dimension = dimension_method() if callable(dimension_method) else None
    return EXPECTED_EMBEDDING_DIMENSION if dimension is None else dimension


def _create_embedding_model(settings: EmbeddingSettings) -> Any:
    """Import and load SentenceTransformer only when an embedding is needed."""
    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(
            settings.model_name,
            device=settings.device,
            local_files_only=settings.local_files_only,
        )
        model.max_seq_length = settings.max_sequence_length
        dimension = _read_embedding_dimension(model)
    except Exception as error:
        raise EmbeddingModelUnavailable(
            "The embedding model could not be loaded from the configured model source."
        ) from error

    if dimension != EXPECTED_EMBEDDING_DIMENSION:
        raise EmbeddingModelUnavailable(
            f"The configured model must produce {EXPECTED_EMBEDDING_DIMENSION}-dimensional embeddings."
        )
    return model


def get_embedding_model(settings: EmbeddingSettings | None = None) -> Any:
    """Return a lazily loaded, cached model, serializing concurrent first loads."""
    active_settings = settings or get_embedding_settings()
    cache_key = _model_cache_key(active_settings)

    with _MODEL_LOAD_LOCK:
        if cache_key not in _MODEL_CACHE:
            try:
                _MODEL_CACHE[cache_key] = _create_embedding_model(active_settings)
            except EmbeddingModelUnavailable:
                raise
            except Exception as error:
                raise EmbeddingModelUnavailable(
                    "The embedding model could not be loaded from the configured model source."
                ) from error
        return _MODEL_CACHE[cache_key]


def clear_embedding_model_cache() -> None:
    """Clear cached model instances, primarily for isolated tests."""
    with _MODEL_LOAD_LOCK:
        _MODEL_CACHE.clear()


def _get_model_dimension(model: Any) -> int:
    """Read and validate the model's declared vector size."""
    dimension = _read_embedding_dimension(model)
    if dimension != EXPECTED_EMBEDDING_DIMENSION:
        raise EmbeddingGenerationError(
            f"Expected {EXPECTED_EMBEDDING_DIMENSION}-dimensional model output."
        )
    return dimension


def _get_active_tokenizer(
    settings: EmbeddingSettings,
    tokenizer: Any | None,
) -> Any:
    """Return the tokenizer corresponding to the configured embedding model."""
    if tokenizer is not None:
        return tokenizer
    try:
        return get_tokenizer(
            local_files_only=settings.local_files_only,
            model_name=settings.model_name,
            model_max_length=settings.max_sequence_length,
        )
    except Exception as error:
        raise EmbeddingTokenizerError(
            "The tokenizer for the configured embedding model is unavailable."
        ) from error


def _validate_text_limits(
    texts: Sequence[str],
    tokenizer: Any,
    settings: EmbeddingSettings,
) -> None:
    """Reject blank or overlong model inputs before model encoding."""
    try:
        special_token_count = tokenizer.num_special_tokens_to_add(pair=False)
    except Exception as error:
        raise EmbeddingTokenizerError(
            "The tokenizer could not determine its special-token count."
        ) from error
    content_token_limit = settings.max_sequence_length - special_token_count
    if content_token_limit <= 0:
        raise EmbeddingTokenizerError(
            "The model sequence limit leaves no room for content tokens."
        )

    for text in texts:
        if not text or not text.strip():
            raise ValueError("Embedding input text cannot be empty.")
        try:
            token_count = count_tokens(text, tokenizer)
        except Exception as error:
            raise EmbeddingTokenizerError("Text tokenization failed.") from error
        if token_count > content_token_limit:
            raise EmbeddingInputTooLong(
                "An embedding input exceeds the model's token limit."
            )


def _validate_embedding_matrix(
    embeddings: Any,
    expected_rows: int,
    expected_dimension: int,
) -> np.ndarray:
    """Check shape, finite values, and unit length for model output."""
    try:
        matrix = np.asarray(embeddings, dtype=np.float32)
    except (TypeError, ValueError) as error:
        raise EmbeddingGenerationError("The model returned invalid embedding data.") from error

    if matrix.shape != (expected_rows, expected_dimension):
        raise EmbeddingGenerationError(
            "The model returned an unexpected embedding shape."
        )
    if not np.isfinite(matrix).all():
        raise EmbeddingGenerationError(
            "The model returned non-finite embedding values."
        )

    vector_norms = np.linalg.norm(matrix, axis=1)
    if np.any(vector_norms <= 1e-12):
        raise EmbeddingGenerationError("The model returned a zero-norm embedding.")
    if not np.allclose(vector_norms, 1.0, rtol=1e-3, atol=1e-3):
        raise EmbeddingGenerationError(
            "The model returned embeddings that are not normalized."
        )
    return matrix


def generate_embeddings(
    texts: Sequence[str],
    *,
    model: Any | None = None,
    tokenizer: Any | None = None,
    settings: EmbeddingSettings | None = None,
) -> np.ndarray:
    """Encode a batch of already-cleaned texts as normalized NumPy vectors."""
    if isinstance(texts, str) or not texts:
        raise ValueError("Provide one or more non-empty texts to embed.")

    active_settings = settings or get_embedding_settings()
    active_tokenizer = _get_active_tokenizer(active_settings, tokenizer)
    _validate_text_limits(texts, active_tokenizer, active_settings)
    active_model = model or get_embedding_model(active_settings)
    expected_dimension = _get_model_dimension(active_model)

    try:
        with _INFERENCE_LOCK:
            embeddings = active_model.encode(
                list(texts),
                batch_size=active_settings.batch_size,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
    except EmbeddingServiceError:
        raise
    except Exception as error:
        raise EmbeddingGenerationError("Embedding generation failed.") from error

    return _validate_embedding_matrix(
        embeddings,
        expected_rows=len(texts),
        expected_dimension=expected_dimension,
    )


def generate_document_embedding(
    text: str,
    *,
    model: Any | None = None,
    tokenizer: Any | None = None,
    settings: EmbeddingSettings | None = None,
) -> DocumentEmbeddingResult:
    """Embed overlapping chunks and combine them using newly covered tokens."""
    if not text or not text.strip():
        raise ValueError("Document text cannot be empty.")

    active_settings = settings or get_embedding_settings()
    active_tokenizer = _get_active_tokenizer(active_settings, tokenizer)
    try:
        original_token_count = count_tokens(text, active_tokenizer)
    except Exception as error:
        raise EmbeddingTokenizerError("Text tokenization failed.") from error

    if original_token_count > active_settings.max_document_tokens:
        raise EmbeddingInputTooLong(
            "The document exceeds the configured processing token limit."
        )

    try:
        chunks = chunk_text(
            text,
            chunk_size=active_settings.chunk_size,
            overlap=active_settings.chunk_overlap,
            tokenizer=active_tokenizer,
            max_sequence_length=active_settings.max_sequence_length,
        )
    except TokenizerOffsetMappingError as error:
        raise EmbeddingTokenizerError(
            f"Text chunking failed: {error}"
        ) from error
    except Exception as error:
        raise EmbeddingTokenizerError(
            "Text chunking failed for the configured tokenizer."
        ) from error

    if not chunks:
        raise ValueError("Document text did not contain any model tokens.")

    chunk_embeddings = generate_embeddings(
        [chunk.text for chunk in chunks],
        model=model,
        tokenizer=active_tokenizer,
        settings=active_settings,
    )

    newly_covered_counts: list[int] = []
    covered_until = 0
    for chunk in chunks:
        if chunk.start_token > covered_until:
            raise EmbeddingGenerationError(
                "Chunk positions contain a gap in the original document."
            )
        newly_covered = chunk.end_token - max(chunk.start_token, covered_until)
        if newly_covered <= 0:
            raise EmbeddingGenerationError("Chunking produced a redundant chunk.")
        newly_covered_counts.append(newly_covered)
        covered_until = max(covered_until, chunk.end_token)

    if covered_until != original_token_count:
        raise EmbeddingGenerationError(
            "Chunking did not cover all tokens in the original document."
        )

    document_embedding = np.average(
        chunk_embeddings,
        axis=0,
        weights=np.asarray(newly_covered_counts, dtype=np.float32),
    )
    if not np.isfinite(document_embedding).all():
        raise EmbeddingGenerationError(
            "The combined document embedding contains non-finite values."
        )

    document_norm = float(np.linalg.norm(document_embedding))
    if document_norm <= 1e-12:
        raise EmbeddingGenerationError(
            "The combined document embedding has zero length."
        )
    document_embedding = (document_embedding / document_norm).astype(np.float32)

    return DocumentEmbeddingResult(
        chunk_embeddings=chunk_embeddings,
        document_embedding=document_embedding,
        chunk_count=len(chunks),
        original_token_count=original_token_count,
        embedding_dimension=chunk_embeddings.shape[1],
        model_name=active_settings.model_name,
        device=active_settings.device,
        normalized=True,
    )
