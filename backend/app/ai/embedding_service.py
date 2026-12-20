"""Cached Hugging Face embeddings for cleaned resume or job-description text."""

import os
from pathlib import Path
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
DEFAULT_ONNX_MODEL_DIRECTORY = Path(__file__).resolve().parents[2] / "models_cache" / "all-MiniLM-L6-v2-onnx"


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
    provider: str = "sentence_transformers"
    onnx_model_path: str | None = None
    onnx_tokenizer_path: str | None = None
    cpu_threads: int = 1
    max_concurrent_requests: int = 1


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


_MODEL_CACHE: dict[tuple[str, str, bool, int, str, str | None, str | None, int], Any] = {}
_MODEL_LOAD_LOCK = threading.Lock()
_INFERENCE_SEMAPHORE_LOCK = threading.Lock()
_INFERENCE_SEMAPHORES: dict[int, threading.BoundedSemaphore] = {}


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
    provider = os.getenv("EMBEDDING_PROVIDER", "sentence_transformers").strip().casefold()
    onnx_model_path = os.getenv(
        "EMBEDDING_ONNX_MODEL_PATH",
        str(DEFAULT_ONNX_MODEL_DIRECTORY / "onnx" / "model.onnx"),
    ).strip()
    onnx_tokenizer_path = os.getenv(
        "EMBEDDING_ONNX_TOKENIZER_PATH",
        str(DEFAULT_ONNX_MODEL_DIRECTORY / "tokenizer.json"),
    ).strip()
    cpu_threads = _read_positive_integer("EMBEDDING_CPU_THREADS", 1)
    max_concurrent_requests = _read_positive_integer("EMBEDDING_MAX_CONCURRENT_REQUESTS", 1)

    if not model_name:
        raise ValueError("EMBEDDING_MODEL_NAME cannot be empty.")
    if not device:
        raise ValueError("EMBEDDING_DEVICE cannot be empty.")
    if provider not in {"sentence_transformers", "onnxruntime"}:
        raise ValueError("EMBEDDING_PROVIDER must be sentence_transformers or onnxruntime.")
    if cpu_threads > 32:
        raise ValueError("EMBEDDING_CPU_THREADS cannot exceed 32.")
    if max_concurrent_requests > 8:
        raise ValueError("EMBEDDING_MAX_CONCURRENT_REQUESTS cannot exceed 8.")
    if provider == "onnxruntime" and (device.casefold() != "cpu" or model_name != MODEL_NAME):
        raise ValueError("The ONNX provider supports the configured MiniLM model on CPU only.")

    return EmbeddingSettings(
        model_name=model_name,
        device=device,
        batch_size=batch_size,
        local_files_only=local_files_only,
        max_document_tokens=max_document_tokens,
        provider=provider,
        onnx_model_path=onnx_model_path,
        onnx_tokenizer_path=onnx_tokenizer_path,
        cpu_threads=cpu_threads,
        max_concurrent_requests=max_concurrent_requests,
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


def _model_cache_key(
    settings: EmbeddingSettings,
) -> tuple[str, str, bool, int, str, str | None, str | None, int]:
    """Return settings that determine the loaded model instance."""
    return (
        settings.model_name,
        settings.device,
        settings.local_files_only,
        settings.max_sequence_length,
        settings.provider,
        settings.onnx_model_path,
        settings.onnx_tokenizer_path,
        settings.cpu_threads,
    )


def _read_embedding_dimension(model: Any) -> int:
    """Read the model dimension using the current API with legacy fallback."""
    dimension_method = getattr(model, "get_embedding_dimension", None)
    if not callable(dimension_method):
        dimension_method = getattr(model, "get_sentence_embedding_dimension", None)

    dimension = dimension_method() if callable(dimension_method) else None
    return EXPECTED_EMBEDDING_DIMENSION if dimension is None else dimension


def _create_embedding_model(settings: EmbeddingSettings) -> Any:
    """Lazily load the selected provider without importing unused ML frameworks."""
    if settings.provider == "onnxruntime":
        return _create_onnx_embedding_model(settings)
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


class _ONNXTokenizerAdapter:
    """Expose the small tokenizer interface used by the shared text chunker."""

    def __init__(self, tokenizer: Any, max_sequence_length: int) -> None:
        self._tokenizer = tokenizer
        self.model_max_length = max_sequence_length

    def __call__(
        self, text: str, *, add_special_tokens: bool,
        return_offsets_mapping: bool, truncation: bool, verbose: bool,
    ) -> dict[str, list[Any]]:
        del truncation, verbose
        encoded = self._tokenizer.encode(text, add_special_tokens=add_special_tokens)
        result: dict[str, list[Any]] = {"input_ids": encoded.ids}
        if return_offsets_mapping:
            result["offset_mapping"] = encoded.offsets
        return result

    def encode(self, text: str, *, add_special_tokens: bool) -> list[int]:
        return self._tokenizer.encode(text, add_special_tokens=add_special_tokens).ids

    def num_special_tokens_to_add(self, *, pair: bool) -> int:
        return self._tokenizer.num_special_tokens_to_add(pair)


class _ONNXEmbeddingModel:
    """CPU ONNX encoder with Sentence Transformers mean-pooling semantics."""

    def __init__(
        self, session: Any, tokenizer: _ONNXTokenizerAdapter,
        cpu_threads: int, max_sequence_length: int,
    ) -> None:
        self.session = session
        self.tokenizer = tokenizer
        self.cpu_threads = cpu_threads
        self.max_sequence_length = max_sequence_length

    def get_embedding_dimension(self) -> int:
        return EXPECTED_EMBEDDING_DIMENSION

    def encode(
        self, texts: list[str], *, batch_size: int, convert_to_numpy: bool,
        normalize_embeddings: bool, show_progress_bar: bool,
    ) -> np.ndarray:
        del convert_to_numpy, show_progress_bar
        vectors: list[np.ndarray] = []
        input_names = {item.name for item in self.session.get_inputs()}
        output_names = {item.name for item in self.session.get_outputs()}
        token_output_name = next(
            (name for name in ("token_embeddings", "last_hidden_state") if name in output_names),
            None,
        )
        if token_output_name is None:
            raise EmbeddingGenerationError("The ONNX model does not expose token embeddings.")

        pad_id = self.tokenizer._tokenizer.token_to_id("[PAD]")
        if pad_id is None:
            raise EmbeddingTokenizerError("The ONNX tokenizer has no padding token.")
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            encodings = [self.tokenizer._tokenizer.encode(text, add_special_tokens=True) for text in batch]
            separator_id = self.tokenizer._tokenizer.token_to_id("[SEP]")
            token_batches: list[list[int]] = []
            attention_batches: list[list[int]] = []
            type_batches: list[list[int]] = []
            for encoding in encodings:
                token_ids = list(encoding.ids)
                tokenizer_mask = list(encoding.attention_mask)
                token_types = list(encoding.type_ids)
                if not (len(token_ids) == len(tokenizer_mask) == len(token_types)):
                    raise EmbeddingTokenizerError(
                        "Tokenizer IDs, attention mask, and token types have different lengths."
                    )
                if any(mask_value not in (0, 1) for mask_value in tokenizer_mask):
                    raise EmbeddingTokenizerError("The tokenizer returned an invalid attention mask.")

                # Keep the tokenizer's mask for existing padding. The pinned
                # tokenizer.json pads to 128, so inferring real-token count from
                # the padded IDs' array length would incorrectly attend to pads.
                active_positions = [
                    position for position, mask_value in enumerate(tokenizer_mask)
                    if mask_value == 1
                ]
                if not active_positions:
                    raise EmbeddingTokenizerError("The tokenizer returned no attended tokens.")
                if len(token_ids) > self.max_sequence_length:
                    real_ids = [token_ids[position] for position in active_positions]
                    real_types = [token_types[position] for position in active_positions]
                    if len(real_ids) > self.max_sequence_length:
                        if separator_id is None:
                            raise EmbeddingTokenizerError(
                                "The ONNX tokenizer has no sequence separator token."
                            )
                        token_ids = real_ids[:self.max_sequence_length - 1] + [separator_id]
                        token_types = real_types[:self.max_sequence_length - 1] + [real_types[-1]]
                    else:
                        token_ids = real_ids
                        token_types = real_types
                    tokenizer_mask = [1] * len(token_ids)
                token_batches.append(token_ids)
                attention_batches.append(tokenizer_mask)
                type_batches.append(token_types)
            max_length = max(len(item) for item in token_batches)
            input_ids = np.full((len(batch), max_length), pad_id, dtype=np.int64)
            attention_mask = np.zeros((len(batch), max_length), dtype=np.int64)
            token_type_ids = np.zeros((len(batch), max_length), dtype=np.int64)
            for row, token_values in enumerate(token_batches):
                token_ids = np.asarray(token_values, dtype=np.int64)
                input_ids[row, :len(token_ids)] = token_ids
                attention_mask[row, :len(token_ids)] = attention_batches[row]
                token_type_ids[row, :len(token_ids)] = type_batches[row]
            feeds: dict[str, np.ndarray] = {}
            if "input_ids" in input_names:
                feeds["input_ids"] = input_ids
            if "attention_mask" in input_names:
                feeds["attention_mask"] = attention_mask
            if "token_type_ids" in input_names:
                feeds["token_type_ids"] = token_type_ids
            try:
                token_embeddings = np.asarray(
                    self.session.run([token_output_name], feeds)[0], dtype=np.float32
                )
            except Exception as error:
                raise EmbeddingGenerationError("ONNX embedding inference failed.") from error
            if token_embeddings.shape[:2] != attention_mask.shape:
                raise EmbeddingGenerationError("The ONNX model returned an unexpected token shape.")
            mask = attention_mask.astype(np.float32)[..., None]
            pooled = (token_embeddings * mask).sum(axis=1) / np.maximum(mask.sum(axis=1), 1e-9)
            if normalize_embeddings:
                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                pooled = pooled / np.maximum(norms, 1e-12)
            vectors.append(pooled.astype(np.float32))
        return np.concatenate(vectors, axis=0)


def _create_onnx_embedding_model(settings: EmbeddingSettings) -> _ONNXEmbeddingModel:
    """Load the pinned local ONNX artifact using CPU-only runtime dependencies."""
    model_path = Path(settings.onnx_model_path or "")
    tokenizer_path = Path(settings.onnx_tokenizer_path or "")
    if not model_path.is_file() or not tokenizer_path.is_file():
        raise EmbeddingModelUnavailable(
            "The local ONNX model or tokenizer is missing. Run prepare_onnx_model.py first."
        )
    try:
        import onnxruntime
        from tokenizers import Tokenizer

        tokenizer = _ONNXTokenizerAdapter(
            Tokenizer.from_file(str(tokenizer_path)), settings.max_sequence_length
        )
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = settings.cpu_threads
        options.inter_op_num_threads = 1
        options.execution_mode = onnxruntime.ExecutionMode.ORT_SEQUENTIAL
        options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_ALL
        session = onnxruntime.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        if "CPUExecutionProvider" not in session.get_providers():
            raise RuntimeError("CPU execution provider is unavailable.")
        return _ONNXEmbeddingModel(
            session, tokenizer, settings.cpu_threads, settings.max_sequence_length
        )
    except EmbeddingServiceError:
        raise
    except Exception as error:
        raise EmbeddingModelUnavailable("The local ONNX embedding model could not be loaded.") from error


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


def _get_inference_semaphore(max_concurrent_requests: int) -> threading.BoundedSemaphore:
    """Return a process-wide inference gate with a configured finite capacity."""
    with _INFERENCE_SEMAPHORE_LOCK:
        semaphore = _INFERENCE_SEMAPHORES.get(max_concurrent_requests)
        if semaphore is None:
            semaphore = threading.BoundedSemaphore(max_concurrent_requests)
            _INFERENCE_SEMAPHORES[max_concurrent_requests] = semaphore
        return semaphore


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
        if settings.provider == "onnxruntime":
            from tokenizers import Tokenizer

            path = Path(settings.onnx_tokenizer_path or "")
            if not path.is_file():
                raise FileNotFoundError("ONNX tokenizer is missing.")
            return _ONNXTokenizerAdapter(Tokenizer.from_file(str(path)), settings.max_sequence_length)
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
        with _get_inference_semaphore(active_settings.max_concurrent_requests):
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
