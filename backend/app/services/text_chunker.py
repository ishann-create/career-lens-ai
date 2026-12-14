"""Token-aware text chunking for embedding model inputs."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Any


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_MAX_SEQUENCE_LENGTH = 256
DEFAULT_CHUNK_SIZE = 200
DEFAULT_OVERLAP = 30
DEFAULT_STRIDE = DEFAULT_CHUNK_SIZE - DEFAULT_OVERLAP


@dataclass(frozen=True)
class TextChunk:
    """One source-text window, with positions measured in full-text tokens.

    ``token_count`` is the number of content tokens produced by tokenizing
    ``text`` without model special tokens. ``start_token`` is inclusive and
    ``end_token`` is exclusive in the tokenized original document.
    """

    chunk_index: int
    text: str
    token_count: int
    start_token: int
    end_token: int


class TokenizerOffsetMappingError(ValueError):
    """Raised when the tokenizer cannot map tokens back to source text."""


@lru_cache(maxsize=8)
def get_tokenizer(
    local_files_only: bool = False,
    model_name: str = MODEL_NAME,
    model_max_length: int = MODEL_MAX_SEQUENCE_LENGTH,
) -> Any:
    """Load and cache the model's fast tokenizer without loading its weights."""
    try:
        from transformers import AutoTokenizer
    except ImportError as error:
        raise RuntimeError(
            "Transformers is required to load the text tokenizer."
        ) from error

    return AutoTokenizer.from_pretrained(
        model_name,
        use_fast=True,
        model_max_length=model_max_length,
        local_files_only=local_files_only,
    )


def count_tokens(text: str, tokenizer: Any | None = None) -> int:
    """Count content tokens, excluding model-added special tokens."""
    if not text or not text.strip():
        return 0

    active_tokenizer = tokenizer or get_tokenizer()
    encoded = active_tokenizer(
        text,
        add_special_tokens=False,
        return_offsets_mapping=False,
        truncation=False,
        verbose=False,
    )
    return len(encoded["input_ids"])


def _get_tokenizer_limit(tokenizer: Any, configured_limit: int) -> int:
    """Return the smaller of the requested limit and tokenizer's own limit."""
    tokenizer_limit = getattr(tokenizer, "model_max_length", None)
    if isinstance(tokenizer_limit, int) and 0 < tokenizer_limit < 1_000_000:
        return min(configured_limit, tokenizer_limit)
    return configured_limit


def _tokenize_with_offsets(
    text: str,
    tokenizer: Any,
) -> tuple[list[int], list[tuple[int, int]]]:
    """Tokenize the full input and get character offsets for every token."""
    encoded = tokenizer(
        text,
        add_special_tokens=False,
        return_offsets_mapping=True,
        truncation=False,
        verbose=False,
    )
    token_ids = encoded["input_ids"]
    offsets = encoded.get("offset_mapping")

    if offsets is None:
        raise TokenizerOffsetMappingError(
            "The tokenizer must support offset mappings; use a fast tokenizer."
        )
    if len(token_ids) != len(offsets):
        raise ValueError("Tokenizer IDs and character offsets do not match.")

    return list(token_ids), [(int(start), int(end)) for start, end in offsets]


def _chunk_token_count(text: str, tokenizer: Any) -> tuple[int, int]:
    """Return content-token and special-token-inclusive counts for a chunk."""
    content_count = len(tokenizer.encode(text, add_special_tokens=False))
    full_input_count = len(tokenizer.encode(text, add_special_tokens=True))
    return content_count, full_input_count


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
    *,
    tokenizer: Any | None = None,
    max_sequence_length: int = MODEL_MAX_SEQUENCE_LENGTH,
) -> list[TextChunk]:
    """Split text into overlapping windows measured in model tokens.

    Chunk text is sliced from the original input using fast-tokenizer offsets.
    The returned token positions refer to the original document, not to a
    re-tokenized chunk. Each chunk's ``token_count`` is checked again after
    reconstructing its text, and model special tokens count toward the 256
    token input limit.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")
    if overlap < 0:
        raise ValueError("overlap cannot be negative.")
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size.")
    if max_sequence_length <= 0:
        raise ValueError("max_sequence_length must be greater than zero.")
    if not text or not text.strip():
        return []

    active_tokenizer = tokenizer or get_tokenizer()
    actual_sequence_limit = _get_tokenizer_limit(
        active_tokenizer,
        max_sequence_length,
    )
    special_token_count = active_tokenizer.num_special_tokens_to_add(pair=False)
    content_token_budget = actual_sequence_limit - special_token_count
    if content_token_budget <= 0:
        raise ValueError("The model sequence limit leaves no room for content tokens.")
    if chunk_size > content_token_budget:
        raise ValueError(
            "chunk_size exceeds the content-token budget after reserving "
            "space for model special tokens."
        )

    token_ids, offsets = _tokenize_with_offsets(text, active_tokenizer)
    if not token_ids:
        return []

    chunks: list[TextChunk] = []
    start_token = 0

    while start_token < len(token_ids):
        end_token = min(start_token + chunk_size, len(token_ids))

        # Ensure the window adds at least one original token beyond the
        # previous chunk, avoiding a redundant final chunk.
        if chunks and end_token <= chunks[-1].end_token:
            end_token = min(chunks[-1].end_token + 1, len(token_ids))

        while end_token > start_token:
            start_character = (
                0 if start_token == 0 else offsets[start_token - 1][1]
            )
            end_character = (
                len(text) if end_token == len(token_ids) else offsets[end_token][0]
            )
            chunk_content = text[start_character:end_character]
            content_count, full_input_count = _chunk_token_count(
                chunk_content,
                active_tokenizer,
            )

            if (
                chunk_content.strip()
                and content_count <= chunk_size
                and full_input_count <= actual_sequence_limit
            ):
                break
            end_token -= 1

        if end_token <= start_token:
            raise ValueError(
                "A token could not fit within the configured model input limit."
            )

        if chunks and end_token <= chunks[-1].end_token:
            # Re-tokenizing an offset slice can occasionally change token
            # boundaries. Continue without overlap rather than repeat content.
            start_token = chunks[-1].end_token
            if start_token >= len(token_ids):
                break
            continue

        chunks.append(
            TextChunk(
                chunk_index=len(chunks),
                text=chunk_content,
                token_count=content_count,
                start_token=start_token,
                end_token=end_token,
            )
        )

        if end_token == len(token_ids):
            break

        # Normally this is exactly ``end_token - overlap``. If retokenizing a
        # sliced chunk shortened its source-token span, advance at least one
        # token to guarantee progress instead of looping indefinitely.
        next_start = max(start_token + 1, end_token - overlap)
        start_token = next_start

    return chunks
