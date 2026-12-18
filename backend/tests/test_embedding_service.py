"""Offline tests for cached embedding generation and API integration."""

import asyncio
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

import httpx
import numpy as np
import pytest
from docx import Document
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
)

from app.ai import embedding_service
from app.ai.embedding_service import (
    DEFAULT_BATCH_SIZE,
    EmbeddingGenerationError,
    EmbeddingInputTooLong,
    EmbeddingModelUnavailable,
    EmbeddingSettings,
    EmbeddingTokenizerError,
    clear_embedding_model_cache,
    generate_document_embedding,
    generate_embeddings,
    get_embedding_model,
    get_embedding_settings,
)
from app.main import app
from workspace_auth import configure_workspace_client


class FakeTokenizer:
    """A deterministic whitespace tokenizer with two model special tokens."""

    model_max_length = 256

    def __call__(
        self,
        text: str,
        *,
        add_special_tokens: bool,
        return_offsets_mapping: bool,
        truncation: bool,
        verbose: bool,
    ) -> dict[str, list]:
        del add_special_tokens, truncation, verbose
        matches = list(re.finditer(r"\S+", text))
        encoded = {"input_ids": list(range(len(matches)))}
        if return_offsets_mapping:
            encoded["offset_mapping"] = [match.span() for match in matches]
        return encoded

    def encode(self, text: str, *, add_special_tokens: bool) -> list[str]:
        tokens = re.findall(r"\S+", text)
        if add_special_tokens:
            return ["[CLS]", *tokens, "[SEP]"]
        return tokens

    def num_special_tokens_to_add(self, *, pair: bool) -> int:
        del pair
        return 2


class FakeEmbeddingModel:
    """A mock model that returns normalized 384-dimensional vectors."""

    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []
        self.max_seq_length: int | None = None
        self.output_override: np.ndarray | None = None
        self.raise_on_encode = False

    def get_sentence_embedding_dimension(self) -> int:
        return 384

    def encode(
        self,
        texts: list[str],
        *,
        batch_size: int,
        convert_to_numpy: bool,
        normalize_embeddings: bool,
        show_progress_bar: bool,
    ) -> np.ndarray:
        self.calls.append(
            {
                "texts": texts,
                "batch_size": batch_size,
                "convert_to_numpy": convert_to_numpy,
                "normalize_embeddings": normalize_embeddings,
                "show_progress_bar": show_progress_bar,
            }
        )
        if self.raise_on_encode:
            raise RuntimeError("mock inference error")
        if self.output_override is not None:
            return self.output_override

        vectors = []
        for text in texts:
            vector = np.zeros(384, dtype=np.float32)
            if text.rstrip().endswith("t3"):
                vector[0] = 1.0
            elif text.rstrip().endswith("t5"):
                vector[1] = 1.0
            elif text.rstrip().endswith("t6"):
                vector[2] = 1.0
            else:
                vector[0] = 1.0
            vectors.append(vector)
        return np.asarray(vectors, dtype=np.float32)


@pytest.fixture
def tokenizer() -> FakeTokenizer:
    return FakeTokenizer()


@pytest.fixture
def settings() -> EmbeddingSettings:
    return EmbeddingSettings(local_files_only=True)


@pytest.fixture(autouse=True)
def clear_model_cache_between_tests(authenticated_workspace):
    clear_embedding_model_cache()
    yield
    clear_embedding_model_cache()


def test_model_is_not_loaded_during_import_or_service_setup():
    assert embedding_service._MODEL_CACHE == {}


def test_model_loading_is_cached(monkeypatch, settings: EmbeddingSettings):
    model = FakeEmbeddingModel()
    load_count = 0

    def create_model(_settings: EmbeddingSettings) -> FakeEmbeddingModel:
        nonlocal load_count
        load_count += 1
        return model

    monkeypatch.setattr(embedding_service, "_create_embedding_model", create_model)

    assert get_embedding_model(settings) is model
    assert get_embedding_model(settings) is model
    assert load_count == 1


def test_concurrent_first_load_only_creates_one_model(
    monkeypatch,
    settings: EmbeddingSettings,
):
    model = FakeEmbeddingModel()
    load_count = 0
    count_lock = threading.Lock()

    def create_model(_settings: EmbeddingSettings) -> FakeEmbeddingModel:
        nonlocal load_count
        with count_lock:
            load_count += 1
        time.sleep(0.02)
        return model

    monkeypatch.setattr(embedding_service, "_create_embedding_model", create_model)
    with ThreadPoolExecutor(max_workers=5) as executor:
        loaded_models = list(executor.map(lambda _: get_embedding_model(settings), range(5)))

    assert all(loaded_model is model for loaded_model in loaded_models)
    assert load_count == 1


def test_environment_configuration_uses_safe_defaults(monkeypatch):
    for name in (
        "EMBEDDING_MODEL_NAME",
        "EMBEDDING_DEVICE",
        "EMBEDDING_BATCH_SIZE",
        "EMBEDDING_LOCAL_FILES_ONLY",
        "EMBEDDING_MAX_DOCUMENT_TOKENS",
    ):
        monkeypatch.delenv(name, raising=False)

    config = get_embedding_settings()

    assert config.model_name == "sentence-transformers/all-MiniLM-L6-v2"
    assert config.device == "cpu"
    assert config.batch_size == DEFAULT_BATCH_SIZE == 16
    assert config.local_files_only is True


def test_environment_configuration_can_override_model_device_and_batch(monkeypatch):
    monkeypatch.setenv("EMBEDDING_MODEL_NAME", "local/test-model")
    monkeypatch.setenv("EMBEDDING_DEVICE", "cpu")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "4")
    monkeypatch.setenv("EMBEDDING_LOCAL_FILES_ONLY", "false")

    config = get_embedding_settings()

    assert config.model_name == "local/test-model"
    assert config.device == "cpu"
    assert config.batch_size == 4
    assert config.local_files_only is False


def test_single_text_embedding_has_expected_shape_and_normalization(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    model = FakeEmbeddingModel()
    result = generate_embeddings(
        ["Python developer"],
        model=model,
        tokenizer=tokenizer,
        settings=settings,
    )

    assert result.shape == (1, 384)
    assert np.linalg.norm(result[0]) == pytest.approx(1.0)
    assert model.calls[0]["normalize_embeddings"] is True


def test_batch_embedding_uses_configured_batch_size(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    model = FakeEmbeddingModel()
    result = generate_embeddings(
        ["Python", "FastAPI", "React"],
        model=model,
        tokenizer=tokenizer,
        settings=settings,
    )

    assert result.shape == (3, 384)
    assert model.calls[0]["batch_size"] == 16
    assert len(model.calls[0]["texts"]) == 3


@pytest.mark.parametrize(
    "output",
    [
        np.zeros((1, 384), dtype=np.float32),
        np.full((1, 384), np.nan, dtype=np.float32),
        np.full((1, 384), np.inf, dtype=np.float32),
        np.ones((1, 383), dtype=np.float32),
    ],
)
def test_invalid_model_outputs_are_rejected(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
    output: np.ndarray,
):
    model = FakeEmbeddingModel()
    model.output_override = output

    with pytest.raises(EmbeddingGenerationError):
        generate_embeddings(
            ["Python"],
            model=model,
            tokenizer=tokenizer,
            settings=settings,
        )


def test_non_normalized_vectors_are_rejected(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    model = FakeEmbeddingModel()
    model.output_override = np.full((1, 384), 1.0, dtype=np.float32)

    with pytest.raises(EmbeddingGenerationError, match="not normalized"):
        generate_embeddings(
            ["Python"],
            model=model,
            tokenizer=tokenizer,
            settings=settings,
        )


def test_model_inference_failure_is_reported_as_embedding_error(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    model = FakeEmbeddingModel()
    model.raise_on_encode = True

    with pytest.raises(EmbeddingGenerationError, match="generation failed"):
        generate_embeddings(
            ["Python"],
            model=model,
            tokenizer=tokenizer,
            settings=settings,
        )


@pytest.mark.parametrize("texts", [[], [""], [" \t "]])
def test_empty_embedding_inputs_are_rejected(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
    texts: list[str],
):
    with pytest.raises(ValueError, match="empty"):
        generate_embeddings(
            texts,
            model=FakeEmbeddingModel(),
            tokenizer=tokenizer,
            settings=settings,
        )


def test_embedding_dimension_prefers_current_method(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    class CurrentDimensionModel(FakeEmbeddingModel):
        def get_embedding_dimension(self) -> int:
            return 384

        def get_sentence_embedding_dimension(self) -> int:
            raise AssertionError("Deprecated method must not be called.")

    result = generate_embeddings(
        ["Python"],
        model=CurrentDimensionModel(),
        tokenizer=tokenizer,
        settings=settings,
    )

    assert result.shape == (1, 384)


def test_declared_model_dimension_must_match_expected_size(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    class WrongDimensionModel(FakeEmbeddingModel):
        def get_sentence_embedding_dimension(self) -> int:
            return 128

    with pytest.raises(EmbeddingGenerationError, match="384"):
        generate_embeddings(
            ["Python"],
            model=WrongDimensionModel(),
            tokenizer=tokenizer,
            settings=settings,
        )


def test_document_embedding_combines_chunks_with_new_token_weights(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    short_chunk_settings = EmbeddingSettings(
        batch_size=3,
        local_files_only=True,
        max_sequence_length=8,
        max_document_tokens=100,
        chunk_size=4,
        chunk_overlap=2,
    )
    model = FakeEmbeddingModel()
    result = generate_document_embedding(
        "t0 t1 t2 t3 t4 t5 t6",
        model=model,
        tokenizer=tokenizer,
        settings=short_chunk_settings,
    )

    assert result.chunk_count == 3
    assert result.original_token_count == 7
    assert result.chunk_embeddings.shape == (3, 384)
    assert result.document_embedding.shape == (384,)
    expected = np.zeros(384, dtype=np.float32)
    expected[:3] = [4.0, 2.0, 1.0]
    expected /= np.linalg.norm(expected)
    assert result.document_embedding == pytest.approx(expected)
    assert np.linalg.norm(result.document_embedding) == pytest.approx(1.0)


def test_single_chunk_document_is_normalized_correctly(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    result = generate_document_embedding(
        "Python and FastAPI",
        model=FakeEmbeddingModel(),
        tokenizer=tokenizer,
        settings=settings,
    )

    assert result.chunk_count == 1
    assert result.original_token_count == 3
    assert result.normalized is True
    assert np.linalg.norm(result.document_embedding) == pytest.approx(1.0)


def test_zero_norm_combined_document_embedding_is_rejected(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    class OpposingModel(FakeEmbeddingModel):
        def encode(self, texts: list[str], **kwargs) -> np.ndarray:
            vectors = np.zeros((len(texts), 384), dtype=np.float32)
            vectors[0, 0] = 1.0
            for index in range(1, len(texts)):
                vectors[index, 0] = -1.0
            return vectors

    short_chunk_settings = EmbeddingSettings(
        local_files_only=True,
        max_sequence_length=8,
        max_document_tokens=100,
        chunk_size=4,
        chunk_overlap=2,
    )
    with pytest.raises(EmbeddingGenerationError, match="zero length"):
        generate_document_embedding(
            "t0 t1 t2 t3 t4 t5 t6 t7",
            model=OpposingModel(),
            tokenizer=tokenizer,
            settings=short_chunk_settings,
        )


def test_long_document_processing_limit_is_enforced(
    tokenizer: FakeTokenizer,
    settings: EmbeddingSettings,
):
    short_limit = EmbeddingSettings(
        local_files_only=True,
        max_document_tokens=3,
    )
    with pytest.raises(EmbeddingInputTooLong):
        generate_document_embedding(
            "one two three four",
            model=FakeEmbeddingModel(),
            tokenizer=tokenizer,
            settings=short_limit,
        )


def test_tokenizer_without_offsets_fails_clearly(
    settings: EmbeddingSettings,
):
    class TokenizerWithoutOffsets(FakeTokenizer):
        def __call__(
            self,
            text,
            *,
            add_special_tokens,
            return_offsets_mapping,
            truncation,
            verbose,
        ):
            del add_special_tokens, return_offsets_mapping, truncation, verbose
            return {"input_ids": [1, 2]}

    with pytest.raises(
        embedding_service.EmbeddingTokenizerError,
        match=(
            "Text chunking failed: The tokenizer must support offset mappings; "
            "use a fast tokenizer"
        ),
    ):
        generate_document_embedding(
            "Python and FastAPI",
            model=FakeEmbeddingModel(),
            tokenizer=TokenizerWithoutOffsets(),
            settings=settings,
        )


def test_model_loading_failure_is_wrapped_safely(
    monkeypatch,
    settings: EmbeddingSettings,
):
    def fail_loading(_settings: EmbeddingSettings):
        raise RuntimeError("path and traceback details")

    monkeypatch.setattr(embedding_service, "_create_embedding_model", fail_loading)

    with pytest.raises(EmbeddingModelUnavailable, match="could not be loaded"):
        get_embedding_model(settings)


def test_sentence_transformer_load_is_lazy_and_uses_configured_arguments(
    monkeypatch,
    settings: EmbeddingSettings,
):
    from types import SimpleNamespace
    import sys

    observed: dict[str, object] = {}
    model = FakeEmbeddingModel()

    def sentence_transformer_factory(model_name: str, **kwargs):
        observed["model_name"] = model_name
        observed.update(kwargs)
        return model

    monkeypatch.setitem(
        sys.modules,
        "sentence_transformers",
        SimpleNamespace(SentenceTransformer=sentence_transformer_factory),
    )
    assert embedding_service._MODEL_CACHE == {}

    loaded_model = embedding_service._create_embedding_model(settings)

    assert loaded_model is model
    assert observed == {
        "model_name": settings.model_name,
        "device": settings.device,
        "local_files_only": settings.local_files_only,
    }
    assert model.max_seq_length == settings.max_sequence_length


def make_pdf(text: str) -> bytes:
    """Build a synthetic one-page PDF with a standard font in memory."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            ),
            NameObject("/ProcSet"): ArrayObject(
                [NameObject("/PDF"), NameObject("/Text")]
            ),
        }
    )
    page[NameObject("/Contents")] = writer._add_object(DecodedStreamObject())
    stream = page["/Contents"].get_object()
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream.set_data(f"BT /F1 12 Tf 10 100 Td ({safe_text}) Tj ET".encode())
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def make_docx(text: str) -> bytes:
    """Build a synthetic single-paragraph DOCX entirely in memory."""
    document = Document()
    document.add_paragraph(text)
    output = BytesIO()
    document.save(output)
    return output.getvalue()


def post_document(filename: str, content: bytes, content_type: str) -> httpx.Response:
    """Post a synthetic document through the ASGI test transport."""
    async def send_request() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            configure_workspace_client(client)
            return await client.post(
                "/api/v1/embeddings/analyze",
                files={"file": (filename, content, content_type)},
            )

    return asyncio.run(send_request())


def fake_document_result(
    _text: str,
    *,
    settings: EmbeddingSettings,
):
    """Return deterministic metadata without loading an embedding model."""
    return embedding_service.DocumentEmbeddingResult(
        chunk_embeddings=np.ones((2, 384), dtype=np.float32),
        document_embedding=np.ones(384, dtype=np.float32),
        chunk_count=2,
        original_token_count=275,
        embedding_dimension=384,
        model_name=settings.model_name,
        device=settings.device,
        normalized=True,
    )


@pytest.mark.parametrize(
    ("filename", "content", "content_type"),
    [
        ("sample.pdf", make_pdf("Python resume"), "application/pdf"),
        (
            "sample.docx",
            make_docx("Python resume"),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
    ],
)
def test_embedding_api_supports_pdf_and_docx_without_exposing_vectors(
    monkeypatch,
    filename: str,
    content: bytes,
    content_type: str,
):
    monkeypatch.setenv(
        "EMBEDDING_MODEL_NAME",
        "sentence-transformers/all-MiniLM-L6-v2",
    )
    monkeypatch.setenv("EMBEDDING_DEVICE", "cpu")
    monkeypatch.setenv("EMBEDDING_BATCH_SIZE", "16")
    monkeypatch.setattr(
        "app.api.embeddings.generate_document_embedding",
        fake_document_result,
    )
    response = post_document(filename, content, content_type)

    assert response.status_code == 200
    payload = response.json()
    assert payload == {
        "filename": filename,
        "model_name": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_dimension": 384,
        "total_chunks": 2,
        "total_tokens": 275,
        "normalized": True,
        "device": "cpu",
        "status": "success",
    }
    assert "document_embedding" not in payload
    assert "chunk_embeddings" not in payload


def test_embedding_api_reports_model_unavailable_safely(monkeypatch):
    def unavailable(_text: str, *, settings: EmbeddingSettings):
        raise EmbeddingModelUnavailable("Model unavailable")

    monkeypatch.setattr(
        "app.api.embeddings.generate_document_embedding",
        unavailable,
    )
    response = post_document("sample.pdf", make_pdf("Python resume"), "application/pdf")

    assert response.status_code == 503
    assert response.json() == {"detail": "Model unavailable"}


def test_embedding_api_rejects_unsupported_upload_before_model_loading():
    response = post_document("resume.txt", b"plain text", "text/plain")

    assert response.status_code == 415


def test_embedding_api_reports_processing_limit(monkeypatch):
    def too_long(_text: str, *, settings: EmbeddingSettings):
        raise EmbeddingInputTooLong("The document exceeds the configured processing token limit.")

    monkeypatch.setattr(
        "app.api.embeddings.generate_document_embedding",
        too_long,
    )
    response = post_document("sample.pdf", make_pdf("Python resume"), "application/pdf")

    assert response.status_code == 413


def test_cached_real_model_integration_when_available():
    settings = EmbeddingSettings(local_files_only=True)
    try:
        model = get_embedding_model(settings)
        tokenizer = embedding_service._get_active_tokenizer(settings, None)
    except (EmbeddingModelUnavailable, EmbeddingTokenizerError) as error:
        pytest.skip(f"Cached embedding model is unavailable: {error}")

    synthetic_resume = (
        "Python, FastAPI, PostgreSQL, Docker, and REST API development experience. "
        * 80
    )
    original_token_count = embedding_service.count_tokens(synthetic_resume, tokenizer)
    assert original_token_count > settings.chunk_size

    result = generate_document_embedding(
        synthetic_resume,
        model=model,
        tokenizer=tokenizer,
        settings=settings,
    )

    assert result.embedding_dimension == 384
    assert result.original_token_count == original_token_count
    assert result.chunk_count > 1
    assert result.chunk_embeddings.shape[1] == 384
    assert np.linalg.norm(result.document_embedding) == pytest.approx(1.0, abs=1e-3)
