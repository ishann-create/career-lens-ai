"""Offline ONNX-provider tests using synthetic tokenizer and session doubles."""

import builtins
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from app.ai.embedding_service import (
    EmbeddingModelUnavailable,
    EmbeddingSettings,
    _ONNXEmbeddingModel,
    _ONNXTokenizerAdapter,
    _create_onnx_embedding_model,
    get_embedding_settings,
)
from compare_embedding_providers import (
    _json_value,
    _safe_failure_detail,
    _sentence_transformer_inputs,
    compare_results,
)


class FakeEncoding:
    def __init__(self, ids: list[int], attention_mask: list[int] | None = None,
                 type_ids: list[int] | None = None) -> None:
        self.ids = ids
        self.offsets = [(index, index + 1) for index in range(len(ids))]
        self.attention_mask = attention_mask or [1] * len(ids)
        self.type_ids = type_ids or [0] * len(ids)


class FakeRawTokenizer:
    def __init__(self, padding_length: int | None = None) -> None:
        self.padding_length = padding_length

    def encode(self, text: str, *, add_special_tokens: bool = True) -> FakeEncoding:
        words = text.split()
        ids = [10 + index for index in range(len(words))]
        token_ids = ([101] + ids + [102]) if add_special_tokens else ids
        attention_mask = [1] * len(token_ids)
        type_ids = [0] * len(token_ids)
        if add_special_tokens and self.padding_length is not None:
            if len(token_ids) > self.padding_length:
                token_ids = token_ids[:self.padding_length]
                attention_mask = attention_mask[:self.padding_length]
                type_ids = type_ids[:self.padding_length]
            else:
                pad_count = self.padding_length - len(token_ids)
                token_ids += [0] * pad_count
                attention_mask += [0] * pad_count
                type_ids += [0] * pad_count
        return FakeEncoding(token_ids, attention_mask, type_ids)

    def token_to_id(self, token: str) -> int | None:
        return {"[PAD]": 0, "[SEP]": 102}.get(token)

    def num_special_tokens_to_add(self, is_pair: bool = False) -> int:
        del is_pair
        return 2


class FakeSession:
    def __init__(self) -> None:
        self.feeds: list[dict[str, np.ndarray]] = []

    def get_inputs(self):
        return [SimpleNamespace(name=name) for name in ("input_ids", "attention_mask", "token_type_ids")]

    def get_outputs(self):
        return [SimpleNamespace(name="token_embeddings")]

    def run(self, names, feeds):
        assert names == ["token_embeddings"]
        self.feeds.append(feeds)
        ids = feeds["input_ids"]
        vectors = np.zeros((*ids.shape, 384), dtype=np.float32)
        vectors[:, :, 0] = ids
        vectors[:, :, 1] = 1.0
        return [vectors]


def test_onnx_provider_matches_shared_pooling_mask_truncation_and_normalization():
    raw_tokenizer = FakeRawTokenizer(padding_length=8)
    tokenizer = _ONNXTokenizerAdapter(raw_tokenizer, max_sequence_length=4)
    session = FakeSession()
    model = _ONNXEmbeddingModel(session, tokenizer, cpu_threads=1, max_sequence_length=4)

    vectors = model.encode(
        ["a b c", "a"], batch_size=2, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )

    feed = session.feeds[0]
    assert feed["input_ids"].tolist() == [
        [101, 10, 11, 102], [101, 10, 102, 0],
    ]
    assert feed["attention_mask"].tolist() == [
        [1, 1, 1, 1], [1, 1, 1, 0],
    ]
    assert feed["token_type_ids"].tolist() == [[0, 0, 0, 0], [0, 0, 0, 0]]
    assert vectors.shape == (2, 384)
    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1.0, 1.0])
    expected_second = np.asarray([213 / 3, 1.0], dtype=np.float32)
    expected_second /= np.linalg.norm(expected_second)
    assert vectors[1, :2] == pytest.approx(expected_second)


def test_onnx_embeddings_are_independent_of_batch_padding():
    """Padding in another batch row must not change the pooled vector."""
    raw_tokenizer = FakeRawTokenizer()
    tokenizer = _ONNXTokenizerAdapter(raw_tokenizer, max_sequence_length=8)

    alone = _ONNXEmbeddingModel(
        FakeSession(), tokenizer, cpu_threads=1, max_sequence_length=8
    ).encode(
        ["a b"], batch_size=1, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )[0]
    with_longer_text = _ONNXEmbeddingModel(
        FakeSession(), tokenizer, cpu_threads=1, max_sequence_length=8
    ).encode(
        ["a b", "a b c"], batch_size=2, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )[0]

    assert alone == pytest.approx(with_longer_text, abs=1e-7)


def test_fixed_tokenizer_padding_uses_encoding_attention_mask_and_keeps_cls_sep():
    """Mirror tokenizer.json's fixed 128-token right-padding configuration."""
    tokenizer = _ONNXTokenizerAdapter(FakeRawTokenizer(padding_length=128), 256)
    session = FakeSession()
    model = _ONNXEmbeddingModel(session, tokenizer, cpu_threads=1, max_sequence_length=256)

    vectors = model.encode(
        ["short sentence", "a much longer synthetic sentence for this batch"],
        batch_size=2, convert_to_numpy=True, normalize_embeddings=True,
        show_progress_bar=False,
    )

    feed = session.feeds[0]
    masks = feed["attention_mask"].tolist()
    ids = feed["input_ids"].tolist()
    assert len(ids[0]) == len(ids[1]) == 128
    assert sum(masks[0]) == 4
    assert sum(masks[1]) == 10
    assert masks[0][:4] == [1, 1, 1, 1]
    assert masks[0][4:] == [0] * 124
    assert ids[0][0] == 101 and ids[0][3] == 102
    assert ids[0][4:] == [0] * 124
    assert vectors.shape == (2, 384)
    assert np.linalg.norm(vectors, axis=1) == pytest.approx([1.0, 1.0])


def test_tokenizers_padding_configuration_mask_is_preserved_by_onnx_inference():
    from tokenizers import Tokenizer, models, pre_tokenizers, processors

    raw = Tokenizer(models.WordLevel(
        vocab={"[PAD]": 0, "[UNK]": 1, "[CLS]": 2, "[SEP]": 3,
               "short": 4, "sentence": 5, "long": 6},
        unk_token="[UNK]",
    ))
    raw.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    raw.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]",
        special_tokens=[("[CLS]", 2), ("[SEP]", 3)],
    )
    raw.enable_padding(length=8, pad_id=0, pad_token="[PAD]", direction="right")
    encoding = raw.encode("short sentence", add_special_tokens=True)
    assert encoding.attention_mask == [1, 1, 1, 1, 0, 0, 0, 0]

    session = FakeSession()
    model = _ONNXEmbeddingModel(
        session, _ONNXTokenizerAdapter(raw, 8), cpu_threads=1, max_sequence_length=8
    )
    model.encode(
        ["short sentence"], batch_size=1, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )

    assert session.feeds[0]["input_ids"].tolist() == [[2, 4, 5, 3, 0, 0, 0, 0]]
    assert session.feeds[0]["attention_mask"].tolist() == [
        [1, 1, 1, 1, 0, 0, 0, 0]
    ]


def test_pre_padded_encoding_mask_is_used_for_mean_pooling():
    tokenizer = _ONNXTokenizerAdapter(FakeRawTokenizer(padding_length=8), 8)
    session = FakeSession()
    model = _ONNXEmbeddingModel(session, tokenizer, cpu_threads=1, max_sequence_length=8)

    vector = model.encode(
        ["a"], batch_size=1, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )[0]

    feeds = session.feeds[0]
    assert feeds["input_ids"].tolist() == [[101, 10, 102, 0, 0, 0, 0, 0]]
    assert feeds["attention_mask"].tolist() == [[1, 1, 1, 0, 0, 0, 0, 0]]
    # Mean pooling sees only CLS, the real token, and SEP, never the five pads.
    unnormalized = np.asarray([213 / 3, 1.0], dtype=np.float32)
    unnormalized /= np.linalg.norm(unnormalized)
    assert vector[:2] == pytest.approx(unnormalized)


def test_onnx_selects_last_hidden_state_when_that_is_the_graph_output():
    class LastHiddenStateSession(FakeSession):
        def get_outputs(self):
            return [SimpleNamespace(name="last_hidden_state")]

        def run(self, names, feeds):
            assert names == ["last_hidden_state"]
            self.feeds.append(feeds)
            ids = feeds["input_ids"]
            vectors = np.zeros((*ids.shape, 384), dtype=np.float32)
            vectors[:, :, 0] = ids
            vectors[:, :, 1] = 1.0
            return [vectors]

    session = LastHiddenStateSession()
    model = _ONNXEmbeddingModel(
        session, _ONNXTokenizerAdapter(FakeRawTokenizer(), 8), 1, 8
    )
    vectors = model.encode(
        ["a b"], batch_size=1, convert_to_numpy=True,
        normalize_embeddings=True, show_progress_bar=False,
    )
    assert vectors.shape == (1, 384)
    assert np.linalg.norm(vectors[0]) == pytest.approx(1.0)


def test_provider_comparison_reports_vector_and_ranking_regressions():
    base = {
        "status": "measured", "dimension": 3,
        "vector_norms": [1.0, 1.0, 1.0, 1.0],
        "vectors": {
            "case:job": [1.0, 0.0, 0.0],
            "case:relevant": [0.8, 0.6, 0.0],
            "case:partial": [0.6, 0.8, 0.0],
            "case:unrelated": [0.0, 0.0, 1.0],
        },
        "token_ids": {"case:job": [101, 7, 102]},
        "local_model_revision": "synthetic-revision",
        "onnx_model_revision": None,
        "onnx_model_sha256": None,
        "onnx_checksum_verified": None,
        "model_inputs_first_batch": {
            "input_ids": [[101, 7, 102]], "attention_mask": [[1, 1, 1]],
        },
        "matching_scores": {"case": 60.0},
        "semantic": {
            "case": {
                "scores": {"relevant": 0.8, "partial": 0.6, "unrelated": 0.0},
                "relevant_over_unrelated": True,
                "complete_order": True,
            }
        },
        "startup_rss_mb": 100.0, "pre_model_rss_mb": 110.0,
        "loaded_model_rss_mb": 200.0, "peak_rss_mb": 220.0,
        "after_first_inference_rss_mb": 210.0,
        "model_load_seconds": 1.0, "cold_inference_seconds": 0.5,
        "warm_inference_seconds": 0.1,
    }
    local = {**base, "provider": "sentence_transformers"}
    cloud = {
        **base,
        "provider": "onnxruntime",
        "vectors": {
            "case:job": [1.0, 0.0, 0.0],
            "case:relevant": [0.2, 0.979795897, 0.0],
            "case:partial": [0.5, 0.866025404, 0.0],
            "case:unrelated": [0.9, 0.0, 0.435889894],
        },
        "matching_scores": {"case": 70.0},
        "semantic": {
            "case": {
                "scores": {"relevant": 0.2, "partial": 0.5, "unrelated": 0.9},
                "relevant_over_unrelated": False,
                "complete_order": False,
            }
        },
        "token_ids": {"case:job": [101, 8, 102]},
        "local_model_revision": None,
        "onnx_model_revision": "synthetic-revision",
        "onnx_model_sha256": "synthetic-checksum",
        "onnx_checksum_verified": True,
        "model_inputs_first_batch": {
            "input_ids": [[101, 8, 102]], "attention_mask": [[1, 1, 1]],
        },
    }

    report = compare_results(local, cloud)

    assert report["ranking_regression_detected"] is True
    assert report["vectors_at_or_above_target"] is False
    assert report["token_ids_match"] is False
    assert report["model_input_tensors_match"] is False
    assert report["model_revision_match"] is True
    assert report["matching_score_differences_cloud_minus_local"] == {"case": 10.0}
    assert report["average_similarity_by_relevance"]["local"] == {
        "relevant": 0.8, "partial": 0.6, "unrelated": 0.0,
    }
    assert report["average_similarity_by_relevance"]["cloud"] == {
        "relevant": 0.2, "partial": 0.5, "unrelated": 0.9,
    }


def test_debug_failure_details_are_location_only_and_sanitized():
    def raise_synthetic_missing_attribute():
        raise AttributeError("do not expose this private exception text", name="missing_method")

    try:
        raise_synthetic_missing_attribute()
    except AttributeError as error:
        details = _safe_failure_detail(error, "synthetic_stage")

    assert details["stage"] == "synthetic_stage"
    assert details["exception_class"] == "AttributeError"
    assert details["missing_attribute"] == "missing_method"
    assert details["filename"] == "test_embedding_onnx.py"
    assert details["function"] == "raise_synthetic_missing_attribute"
    assert isinstance(details["line"], int)
    assert "private exception text" not in repr(details)


def test_comparison_input_conversion_supports_mixed_tensor_array_and_container_types():
    class SyntheticTorchTensor:
        def __init__(self, values):
            self.values = values
            self.detached = False
            self.moved_to_cpu = False

        def detach(self):
            self.detached = True
            return self

        def cpu(self):
            self.moved_to_cpu = True
            return self

        def tolist(self):
            return self.values

    tensor = SyntheticTorchTensor([[101, 5, 102]])
    converted = _json_value({
        "input_ids": tensor,
        "attention_mask": np.asarray([[1, 1, 1]], dtype=np.int64),
        "token_type_ids": ([0, 0, 0],),
        "metadata": {"ready": True, "count": 3, "optional": None},
    })

    assert tensor.detached and tensor.moved_to_cpu
    assert converted == {
        "input_ids": [[101, 5, 102]],
        "attention_mask": [[1, 1, 1]],
        "token_type_ids": [[0, 0, 0]],
        "metadata": {"ready": True, "count": 3, "optional": None},
    }


def test_sentence_transformer_input_inspection_prefers_preprocess():
    class PreprocessModel:
        def __init__(self):
            self.preprocess_calls = 0
            self.tokenize_calls = 0

        def preprocess(self, texts):
            self.preprocess_calls += 1
            assert texts == ["synthetic input"]
            return {
                "input_ids": np.asarray([[101, 5, 102]], dtype=np.int64),
                "attention_mask": [ [1, 1, 1] ],
                "token_type_ids": ( [0, 0, 0], ),
            }

        def tokenize(self, _texts):
            self.tokenize_calls += 1
            raise AssertionError("Deprecated tokenize should not be called when preprocess exists.")

    model = PreprocessModel()
    result = _sentence_transformer_inputs(model, ["synthetic input"])

    assert result == {
        "input_ids": [[101, 5, 102]],
        "attention_mask": [[1, 1, 1]],
        "token_type_ids": [[0, 0, 0]],
    }
    assert model.preprocess_calls == 1
    assert model.tokenize_calls == 0


def test_onnx_tokenizer_adapter_supports_existing_chunker_contract():
    tokenizer = _ONNXTokenizerAdapter(FakeRawTokenizer(), max_sequence_length=4)
    encoded = tokenizer(
        "a b", add_special_tokens=False, return_offsets_mapping=True,
        truncation=False, verbose=False,
    )
    assert encoded["input_ids"] == [10, 11]
    assert encoded["offset_mapping"] == [(0, 1), (1, 2)]
    assert tokenizer.num_special_tokens_to_add(pair=False) == 2


def test_onnx_model_missing_files_fail_safely(tmp_path):
    tokenizer_path = tmp_path / "tokenizer.json"
    tokenizer_path.write_text("synthetic", encoding="utf-8")
    settings = EmbeddingSettings(
        provider="onnxruntime",
        onnx_model_path=str(tmp_path / "missing.onnx"),
        onnx_tokenizer_path=str(tokenizer_path),
    )

    with pytest.raises(EmbeddingModelUnavailable, match="ONNX model or tokenizer is missing"):
        _create_onnx_embedding_model(settings)


def test_onnx_settings_are_opt_in_and_configurable(monkeypatch):
    monkeypatch.setenv("EMBEDDING_PROVIDER", "onnxruntime")
    monkeypatch.setenv("EMBEDDING_CPU_THREADS", "2")
    monkeypatch.setenv("EMBEDDING_MAX_CONCURRENT_REQUESTS", "3")

    settings = get_embedding_settings()

    assert settings.provider == "onnxruntime"
    assert settings.cpu_threads == 2
    assert settings.max_concurrent_requests == 3
    assert settings.device == "cpu"


def test_sentence_transformer_remains_the_default_provider(monkeypatch):
    monkeypatch.delenv("EMBEDDING_PROVIDER", raising=False)
    assert get_embedding_settings().provider == "sentence_transformers"


def test_onnx_factory_does_not_import_torch_transformers_or_sentence_transformers(
    monkeypatch, tmp_path,
):
    model_path = tmp_path / "model.onnx"
    tokenizer_path = tmp_path / "tokenizer.json"
    model_path.write_bytes(b"synthetic")
    tokenizer_path.write_text("synthetic", encoding="utf-8")
    settings = EmbeddingSettings(
        provider="onnxruntime", onnx_model_path=str(model_path),
        onnx_tokenizer_path=str(tokenizer_path),
    )
    fake_ort = SimpleNamespace(
        SessionOptions=lambda: SimpleNamespace(),
        ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL="sequential"),
        GraphOptimizationLevel=SimpleNamespace(ORT_ENABLE_ALL="all"),
        InferenceSession=lambda *args, **kwargs: SimpleNamespace(
            get_providers=lambda: ["CPUExecutionProvider"]
        ),
    )
    fake_tokenizers = SimpleNamespace(Tokenizer=SimpleNamespace(from_file=lambda _path: FakeRawTokenizer()))
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)
    monkeypatch.setitem(sys.modules, "tokenizers", fake_tokenizers)
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".", 1)[0] in {"torch", "transformers", "sentence_transformers"}:
            raise AssertionError(f"Unexpected heavy runtime import: {name}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    loaded = _create_onnx_embedding_model(settings)

    assert loaded.get_embedding_dimension() == 384
