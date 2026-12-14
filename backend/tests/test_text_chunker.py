"""Offline unit tests and a cached-tokenizer integration test."""

import re

import pytest

from app.services.text_chunker import (
    DEFAULT_CHUNK_SIZE,
    DEFAULT_OVERLAP,
    MODEL_MAX_SEQUENCE_LENGTH,
    chunk_text,
    count_tokens,
    get_tokenizer,
)


class FakeTokenizer:
    """A small deterministic tokenizer for offline chunking tests."""

    model_max_length = 256

    def __init__(self) -> None:
        self.call_options: list[tuple[bool, bool]] = []

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
        verbose: bool,
    ) -> dict[str, list]:
        del add_special_tokens
        self.call_options.append((truncation, verbose))
        matches = list(re.finditer(r"\S+", text))
        result = {"input_ids": list(range(len(matches)))}
        if return_offsets_mapping:
            result["offset_mapping"] = [match.span() for match in matches]
        return result

    def encode(self, text: str, *, add_special_tokens: bool) -> list[str]:
        token_ids = re.findall(r"\S+", text)
        if add_special_tokens:
            return ["[CLS]", *token_ids, "[SEP]"]
        return token_ids

    def num_special_tokens_to_add(self, *, pair: bool) -> int:
        del pair
        return 2


@pytest.fixture
def tokenizer() -> FakeTokenizer:
    return FakeTokenizer()


def test_empty_and_whitespace_text_return_no_chunks(tokenizer: FakeTokenizer):
    assert chunk_text("", tokenizer=tokenizer) == []
    assert chunk_text(" \t\n ", tokenizer=tokenizer) == []


def test_count_tokens_uses_the_injected_tokenizer(tokenizer: FakeTokenizer):
    assert count_tokens("Python 3.12 and FastAPI", tokenizer) == 4
    assert count_tokens(" \n ", tokenizer) == 0


def test_long_document_counting_preserves_tokens_without_truncation(
    tokenizer: FakeTokenizer,
):
    text = " ".join(f"position{index}" for index in range(601))

    assert count_tokens(text, tokenizer) == 601
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert chunks[0].start_token == 0
    assert chunks[-1].end_token == 601
    assert all(truncation is False for truncation, _ in tokenizer.call_options)
    assert all(verbose is False for _, verbose in tokenizer.call_options)
    for chunk in chunks:
        assert len(tokenizer.encode(chunk.text, add_special_tokens=True)) <= (
            MODEL_MAX_SEQUENCE_LENGTH
        )


def test_short_text_returns_one_chunk(tokenizer: FakeTokenizer):
    chunks = chunk_text("Python and FastAPI", tokenizer=tokenizer)

    assert len(chunks) == 1
    assert chunks[0].text == "Python and FastAPI"
    assert chunks[0].chunk_index == 0
    assert chunks[0].token_count == 3
    assert chunks[0].start_token == 0
    assert chunks[0].end_token == 3


def test_exact_chunk_size_returns_one_full_chunk(tokenizer: FakeTokenizer):
    text = " ".join(f"token{index}" for index in range(DEFAULT_CHUNK_SIZE))
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert len(chunks) == 1
    assert chunks[0].token_count == DEFAULT_CHUNK_SIZE
    assert chunks[0].start_token == 0
    assert chunks[0].end_token == DEFAULT_CHUNK_SIZE


def test_one_token_over_chunk_size_creates_overlapping_final_chunk(
    tokenizer: FakeTokenizer,
):
    text = " ".join(f"token{index}" for index in range(DEFAULT_CHUNK_SIZE + 1))
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert len(chunks) == 2
    assert chunks[0].start_token == 0
    assert chunks[0].end_token == DEFAULT_CHUNK_SIZE
    assert chunks[1].start_token == DEFAULT_CHUNK_SIZE - DEFAULT_OVERLAP
    assert chunks[1].end_token == DEFAULT_CHUNK_SIZE + 1
    assert chunks[1].text.endswith(f"token{DEFAULT_CHUNK_SIZE}")


def test_long_text_has_expected_overlap_and_token_order(tokenizer: FakeTokenizer):
    text = " ".join(f"word{index}" for index in range(450))
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert [(chunk.start_token, chunk.end_token) for chunk in chunks] == [
        (0, 200),
        (170, 370),
        (340, 450),
    ]
    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2]
    for previous, current in zip(chunks, chunks[1:]):
        assert current.start_token <= previous.end_token
        assert current.end_token > previous.end_token


@pytest.mark.parametrize(
    ("chunk_size", "overlap", "message"),
    [
        (0, 0, "chunk_size"),
        (-1, 0, "chunk_size"),
        (10, -1, "overlap"),
        (10, 10, "smaller than"),
        (10, 11, "smaller than"),
    ],
)
def test_invalid_chunk_configuration_raises_value_error(
    tokenizer: FakeTokenizer,
    chunk_size: int,
    overlap: int,
    message: str,
):
    with pytest.raises(ValueError, match=message):
        chunk_text("some words", chunk_size, overlap, tokenizer=tokenizer)


def test_chunk_size_cannot_exceed_model_content_budget(tokenizer: FakeTokenizer):
    with pytest.raises(ValueError, match="content-token budget"):
        chunk_text(
            "some words",
            chunk_size=7,
            overlap=1,
            tokenizer=tokenizer,
            max_sequence_length=8,
        )


def test_tokenizer_model_limit_is_respected(tokenizer: FakeTokenizer):
    tokenizer.model_max_length = 64
    with pytest.raises(ValueError, match="content-token budget"):
        chunk_text(
            "some words",
            chunk_size=63,
            overlap=2,
            tokenizer=tokenizer,
        )


def test_chunking_preserves_technical_terms_and_unicode(tokenizer: FakeTokenizer):
    technical_text = "C++ C# .NET Node.js CI/CD हिन्दी React Native"
    tokens = [f"item{index}" for index in range(205)]
    text = " ".join(tokens[:100] + [technical_text] + tokens[100:])
    chunks = chunk_text(text, tokenizer=tokenizer)
    joined_chunk_text = "\n".join(chunk.text for chunk in chunks)

    for term in ("C++", "C#", ".NET", "Node.js", "CI/CD", "हिन्दी", "React Native"):
        assert term in joined_chunk_text


def test_final_chunk_is_not_redundant_and_contains_final_text(
    tokenizer: FakeTokenizer,
):
    text = " ".join(f"entry{index}" for index in range(401))
    text += " FINAL EDUCATION AND CERTIFICATIONS SECTION"
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert chunks[-1].text.endswith("CERTIFICATIONS SECTION")
    assert chunks[-1].end_token == count_tokens(text, tokenizer)
    assert chunks[-1].end_token > chunks[-2].end_token


def test_chunks_fit_model_input_and_have_deterministic_output(
    tokenizer: FakeTokenizer,
):
    text = " ".join(f"skill{index}" for index in range(700))
    first_result = chunk_text(text, tokenizer=tokenizer)
    second_result = chunk_text(text, tokenizer=tokenizer)

    assert first_result == second_result
    for chunk in first_result:
        assert chunk.token_count <= DEFAULT_CHUNK_SIZE
        assert len(tokenizer.encode(chunk.text, add_special_tokens=True)) <= (
            MODEL_MAX_SEQUENCE_LENGTH
        )


def test_token_positions_cover_the_full_input_without_gaps(
    tokenizer: FakeTokenizer,
):
    text = " ".join(f"position{index}" for index in range(501))
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert chunks[0].start_token == 0
    assert chunks[-1].end_token == 501
    for previous, current in zip(chunks, chunks[1:]):
        assert current.start_token <= previous.end_token
        assert current.end_token > previous.end_token


def test_cached_hugging_face_tokenizer_when_available():
    try:
        tokenizer = get_tokenizer(local_files_only=True)
    except Exception as error:
        pytest.skip(f"Cached Hugging Face tokenizer is unavailable: {error}")

    text = (
        "Python 3.12, C++, C#, .NET, Node.js, and CI/CD. "
        "This synthetic resume sentence is repeated to exercise token offsets. "
    ) * 80
    chunks = chunk_text(text, tokenizer=tokenizer)

    assert len(chunks) > 1
    assert chunks[0].start_token == 0
    assert chunks[-1].end_token == count_tokens(text, tokenizer)
    assert "CI/CD" in "\n".join(chunk.text for chunk in chunks)
    for chunk in chunks:
        assert chunk.token_count <= DEFAULT_CHUNK_SIZE
        assert len(tokenizer.encode(chunk.text, add_special_tokens=True)) <= (
            MODEL_MAX_SEQUENCE_LENGTH
        )
