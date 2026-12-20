"""Compare local Sentence Transformers and cloud ONNX embeddings.

Run from ``backend`` with separate Python environments. The parent process
starts one child for each provider so their model memory is not combined.
No models are downloaded and all compared inputs come from synthetic fixtures.
Memory uses the Windows PSAPI working-set API or Linux /proc, so no extra
benchmark package such as psutil is required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback
from collections.abc import Mapping
from typing import Any


BACKEND_DIR = Path(__file__).resolve().parent
REPO_DIR = BACKEND_DIR.parent
SEMANTIC_FIXTURES = BACKEND_DIR / "benchmarks" / "semantic_cases.json"
ACCURACY_FIXTURES = BACKEND_DIR / "benchmarks" / "accuracy_cases.json"
LABELS = ("relevant", "partial", "unrelated")


def _json_value(value: Any) -> Any:
    """Convert supported tensor/array/container values without stringifying data."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Preprocessed model inputs contain a non-finite number.")
        return value
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("Preprocessed model input mappings must use string keys.")
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]

    detach = getattr(value, "detach", None)
    if callable(detach):
        detached = detach()
        cpu = getattr(detached, "cpu", None)
        if callable(cpu):
            detached = cpu()
        tolist = getattr(detached, "tolist", None)
        if callable(tolist):
            return _json_value(tolist())
        value = detached

    tolist = getattr(value, "tolist", None)
    if callable(tolist):
        return _json_value(tolist())
    item = getattr(value, "item", None)
    if callable(item):
        return _json_value(item())
    raise TypeError(f"Unsupported preprocessed model input type: {type(value).__name__}")


def _sentence_transformer_inputs(model: Any, texts: list[str]) -> dict[str, Any]:
    """Inspect the same preprocessing contract used for model inference."""
    preprocess = getattr(model, "preprocess", None)
    if callable(preprocess):
        encoded_inputs = preprocess(texts)
    else:
        tokenize = getattr(model, "tokenize", None)
        if not callable(tokenize):
            raise AttributeError("SentenceTransformer exposes neither preprocess nor tokenize.")
        encoded_inputs = tokenize(texts)
    if not isinstance(encoded_inputs, Mapping):
        raise TypeError("SentenceTransformer preprocessing did not return a mapping.")
    return {name: _json_value(value) for name, value in encoded_inputs.items()}


def _windows_memory_mb() -> tuple[float | None, float | None]:
    """Return current and peak working set on Windows using the PSAPI API."""
    import ctypes
    from ctypes import wintypes

    class ProcessMemoryCounters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = ProcessMemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("Psapi.dll", use_last_error=True)
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    get_memory_info = psapi.GetProcessMemoryInfo
    get_memory_info.argtypes = (
        wintypes.HANDLE,
        ctypes.POINTER(ProcessMemoryCounters),
        wintypes.DWORD,
    )
    get_memory_info.restype = wintypes.BOOL
    process = kernel32.GetCurrentProcess()
    if not get_memory_info(process, ctypes.byref(counters), counters.cb):
        return None, None
    return (
        counters.WorkingSetSize / (1024 * 1024),
        counters.PeakWorkingSetSize / (1024 * 1024),
    )


def _current_rss_mb() -> float | None:
    """Read current process RSS with OS APIs; return None if unavailable."""
    if sys.platform == "win32":
        return _windows_memory_mb()[0]

    statm = Path("/proc/self/statm")
    if statm.exists():
        resident_pages = int(statm.read_text(encoding="ascii").split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
    return None


def _peak_rss_mb() -> float | None:
    """Read peak resident memory using the platform resource API."""
    if sys.platform == "win32":
        return _windows_memory_mb()[1]
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports KiB.
    return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024


def _safe_failure_detail(error: Exception, stage: str) -> dict[str, Any]:
    """Return code location metadata without exposing exception text or paths."""
    frames = traceback.extract_tb(error.__traceback__)
    frame = frames[-1] if frames else None
    attribute_name = getattr(error, "name", None)
    if not isinstance(attribute_name, str) or not attribute_name.isidentifier():
        attribute_name = None
    return {
        "stage": stage,
        "exception_class": type(error).__name__,
        "missing_attribute": attribute_name,
        "filename": Path(frame.filename).name if frame else None,
        "function": frame.name if frame else None,
        "line": frame.lineno if frame else None,
    }


def _worker(output_path: Path, provider: str, debug: bool = False) -> int:
    """Run one provider in an isolated child process and write JSON results."""
    started_rss = _current_rss_mb()
    stage = "runtime_imports"
    try:
        import numpy as np

        from app.ai.embedding_service import (
            _get_active_tokenizer,
            generate_embeddings,
            get_embedding_model,
            get_embedding_settings,
        )
        from app.services.matching_engine import analyze_resume_job_match
        from app.services.resume_processor import ProcessedResume
        from app.services.text_preprocessor import clean_resume_text
        from app.services.scoring_service import cosine_similarity

        stage = "provider_configuration"
        settings = get_embedding_settings()
        if settings.provider != provider:
            raise RuntimeError("Selected provider was not applied in the child process.")
        stage = "synthetic_fixture_loading"
        semantic_cases = json.loads(SEMANTIC_FIXTURES.read_text(encoding="utf-8"))
        accuracy_cases = json.loads(ACCURACY_FIXTURES.read_text(encoding="utf-8"))
        texts: list[str] = []
        positions: list[str] = []
        for case in semantic_cases:
            for label in ("job", *LABELS):
                texts.append(case[label])
                positions.append(f"{case['id']}:{label}")

        stage = "tokenizer_initialization"
        tokenizer = _get_active_tokenizer(settings, None)
        sample_tokens = {
            key: tokenizer.encode(text, add_special_tokens=True)
            for key, text in zip(positions, texts, strict=True)
        }
        rss_before_model = _current_rss_mb()
        model_load_started = time.perf_counter()
        stage = "model_initialization"
        model = get_embedding_model(settings)
        model_load_seconds = time.perf_counter() - model_load_started
        rss_after_model = _current_rss_mb()
        model_inputs: dict[str, Any]
        if provider == "sentence_transformers":
            stage = "sentence_transformers_input_inspection"
            model_inputs = _sentence_transformer_inputs(
                model, texts[: settings.batch_size]
            )
        else:
            real_session = model.session

            class CapturingSession:
                def __init__(self, session: Any) -> None:
                    self.session = session
                    self.first_inputs: dict[str, Any] | None = None

                def get_inputs(self):
                    return self.session.get_inputs()

                def get_outputs(self):
                    return self.session.get_outputs()

                def run(self, output_names: list[str], feeds: dict[str, Any]):
                    if self.first_inputs is None:
                        self.first_inputs = {
                            name: value.tolist() for name, value in feeds.items()
                        }
                    return self.session.run(output_names, feeds)

            capture = CapturingSession(real_session)
            model.session = capture
            model_inputs = {}
        stage = "model_revision_inspection"
        local_model_revision = None
        if provider == "sentence_transformers":
            modules = getattr(model, "_modules", {})
            transformer = modules.get("0") if hasattr(modules, "get") else None
            config = getattr(getattr(transformer, "auto_model", None), "config", None)
            local_model_revision = getattr(config, "_commit_hash", None)
        onnx_sha256 = None
        onnx_model_revision = None
        onnx_checksum_verified = None
        if provider == "onnxruntime":
            from prepare_onnx_model import MODEL_ONNX_SHA256, MODEL_REVISION

            onnx_model_revision = MODEL_REVISION
            model_path = Path(settings.onnx_model_path or "")
            digest = hashlib.sha256()
            with model_path.open("rb") as model_file:
                for block in iter(lambda: model_file.read(1024 * 1024), b""):
                    digest.update(block)
            onnx_sha256 = digest.hexdigest()
            onnx_checksum_verified = onnx_sha256 == MODEL_ONNX_SHA256

        stage = "cold_embedding_inference"
        cold_started = time.perf_counter()
        vectors = generate_embeddings(texts, model=model, tokenizer=tokenizer, settings=settings)
        cold_seconds = time.perf_counter() - cold_started
        rss_after_first_inference = _current_rss_mb()
        if provider == "onnxruntime":
            model_inputs = capture.first_inputs or {}
        stage = "warm_embedding_inference"
        warm_started = time.perf_counter()
        generate_embeddings(texts, model=model, tokenizer=tokenizer, settings=settings)
        warm_seconds = time.perf_counter() - warm_started

        stage = "semantic_ranking_calculation"
        vector_map = {
            key: vector.astype(np.float32).tolist()
            for key, vector in zip(positions, vectors, strict=True)
        }
        semantic_results: dict[str, dict[str, Any]] = {}
        for case in semantic_cases:
            case_id = case["id"]
            job_vector = vectors[positions.index(f"{case_id}:job")]
            scores = {
                label: cosine_similarity(
                    job_vector, vectors[positions.index(f"{case_id}:{label}")]
                )
                for label in LABELS
            }
            semantic_results[case_id] = {
                "scores": scores,
                "relevant_over_unrelated": scores["relevant"] > scores["unrelated"],
                "complete_order": scores["relevant"] > scores["partial"] > scores["unrelated"],
            }

        stage = "final_matching_score_calculation"
        matching_scores: dict[str, float | None] = {}
        for case in accuracy_cases:
            resume_text = clean_resume_text(case["resume"])
            resume = ProcessedResume(
                filename="synthetic-benchmark.txt", page_count=None,
                extracted_text=resume_text, cleaned_text=resume_text,
            )
            result = analyze_resume_job_match(resume, case["job"], case.get("role"))
            matching_scores[case["id"]] = result.overall_score

        result = {
            "status": "measured",
            "provider": provider,
            "model_name": settings.model_name,
            "local_model_revision": local_model_revision,
            "onnx_model_revision": onnx_model_revision,
            "onnx_model_sha256": onnx_sha256,
            "onnx_checksum_verified": onnx_checksum_verified,
            "dimension": int(vectors.shape[1]),
            "vector_norms": [float(value) for value in np.linalg.norm(vectors, axis=1)],
            "startup_rss_mb": started_rss,
            "pre_model_rss_mb": rss_before_model,
            "loaded_model_rss_mb": rss_after_model,
            "after_first_inference_rss_mb": rss_after_first_inference,
            "peak_rss_mb": _peak_rss_mb(),
            "model_load_seconds": model_load_seconds,
            "cold_inference_seconds": cold_seconds,
            "warm_inference_seconds": warm_seconds,
            "token_ids": sample_tokens,
            "model_inputs_first_batch": model_inputs,
            "vectors": vector_map,
            "semantic": semantic_results,
            "matching_scores": matching_scores,
        }
    except Exception as error:
        # The fixtures are synthetic; do not emit paths, raw exception details,
        # or potentially environment-derived values into a shared report.
        result = {
            "status": "unavailable",
            "provider": provider,
            "failure_class": type(error).__name__,
        }
        if debug:
            result["diagnostic"] = _safe_failure_detail(error, stage)
    output_path.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
    return 0


def _compare(local: dict[str, Any], cloud: dict[str, Any]) -> dict[str, Any]:
    """Summarize vector agreement, ranking, and final-score differences."""
    if local.get("status") != "measured" or cloud.get("status") != "measured":
        return {"status": "unavailable", "local": local, "cloud": cloud}

    import numpy as np

    keys = sorted(set(local["vectors"]) & set(cloud["vectors"]))
    cosine_values = [
        float(np.dot(local["vectors"][key], cloud["vectors"][key]))
        for key in keys
    ]
    score_differences = {
        case_id: (
            None if local["matching_scores"][case_id] is None
            or cloud["matching_scores"][case_id] is None
            else round(cloud["matching_scores"][case_id] - local["matching_scores"][case_id], 6)
        )
        for case_id in local["matching_scores"]
    }
    valid_differences = [value for value in score_differences.values() if value is not None]
    rank_disagreements = [
        case_id for case_id in local["semantic"]
        if local["semantic"][case_id]["relevant_over_unrelated"]
        != cloud["semantic"][case_id]["relevant_over_unrelated"]
        or local["semantic"][case_id]["complete_order"]
        != cloud["semantic"][case_id]["complete_order"]
    ]
    average_similarity = {
        provider_name: {
            label: sum(result["scores"][label] for result in provider["semantic"].values())
            / len(provider["semantic"])
            for label in LABELS
        }
        for provider_name, provider in (("local", local), ("cloud", cloud))
    }
    return {
        "status": "measured",
        "identical_synthetic_inputs": True,
        "embedding_dimensions": {"local": local["dimension"], "cloud": cloud["dimension"]},
        "local_norm_range": [min(local["vector_norms"]), max(local["vector_norms"])],
        "cloud_norm_range": [min(cloud["vector_norms"]), max(cloud["vector_norms"])],
        "mean_cross_provider_cosine": sum(cosine_values) / len(cosine_values),
        "minimum_cross_provider_cosine": min(cosine_values),
        "mismatched_input_id_samples": [
            key for key in local["token_ids"]
            if local["token_ids"][key] != cloud["token_ids"].get(key)
        ],
        "model_input_tensors_match": (
            local["model_inputs_first_batch"] == cloud["model_inputs_first_batch"]
        ),
        "semantic_rank_disagreements": rank_disagreements,
        "semantic_case_count": len(local["semantic"]),
        "local_complete_order_count": sum(x["complete_order"] for x in local["semantic"].values()),
        "cloud_complete_order_count": sum(x["complete_order"] for x in cloud["semantic"].values()),
        "average_similarity_by_relevance": average_similarity,
        "local_failed_complete_order_ids": [
            case_id for case_id, result in local["semantic"].items()
            if not result["complete_order"]
        ],
        "cloud_failed_complete_order_ids": [
            case_id for case_id, result in cloud["semantic"].items()
            if not result["complete_order"]
        ],
        "matching_score_differences_cloud_minus_local": score_differences,
        "mean_absolute_matching_score_difference": (
            sum(abs(value) for value in valid_differences) / len(valid_differences)
            if valid_differences else None
        ),
        "local_memory_and_latency": {
            key: local[key] for key in (
                "startup_rss_mb", "pre_model_rss_mb", "loaded_model_rss_mb",
                "after_first_inference_rss_mb", "peak_rss_mb", "model_load_seconds", "cold_inference_seconds",
                "warm_inference_seconds",
            )
        },
        "cloud_memory_and_latency": {
            key: cloud[key] for key in (
                "startup_rss_mb", "pre_model_rss_mb", "loaded_model_rss_mb",
                "after_first_inference_rss_mb", "peak_rss_mb", "model_load_seconds", "cold_inference_seconds",
                "warm_inference_seconds",
            )
        },
        "token_ids_match": local["token_ids"] == cloud["token_ids"],
        "local_model_revision": local.get("local_model_revision"),
        "onnx_model_revision": cloud.get("onnx_model_revision"),
        "model_revision_match": (
            None if not local.get("local_model_revision")
            else local["local_model_revision"] == cloud.get("onnx_model_revision")
        ),
        "onnx_model_sha256": cloud.get("onnx_model_sha256"),
        "onnx_checksum_verified": cloud.get("onnx_checksum_verified"),
        "ranking_regression_detected": (
            sum(x["complete_order"] for x in cloud["semantic"].values())
            < sum(x["complete_order"] for x in local["semantic"].values())
        ),
        "vectors_at_or_above_target": bool(cosine_values) and min(cosine_values) >= 0.999,
    }


def compare_results(local: dict[str, Any], cloud: dict[str, Any]) -> dict[str, Any]:
    """Public comparison helper used by focused diagnostic tests."""
    return _compare(local, cloud)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-python", type=Path, default=BACKEND_DIR / ".venv" / "Scripts" / "python.exe")
    parser.add_argument("--cloud-python", type=Path, default=BACKEND_DIR / ".venv-cloud" / "Scripts" / "python.exe")
    parser.add_argument("--report", type=Path, default=BACKEND_DIR / "benchmark-results" / "embedding-provider-comparison.json")
    parser.add_argument("--debug", action="store_true", help="Add sanitized failure locations to the report and print a concise diagnostic.")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--provider", choices=("sentence_transformers", "onnxruntime"), help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--debug-worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        if args.provider is None or args.output is None:
            parser.error("worker mode requires provider and output")
        return _worker(args.output, args.provider, args.debug_worker)

    children: dict[str, dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="careerlens-embedding-compare-") as directory:
        for provider, interpreter in (
            ("sentence_transformers", args.local_python),
            ("onnxruntime", args.cloud_python),
        ):
            output_path = Path(directory) / f"{provider}.json"
            if not interpreter.is_file():
                children[provider] = {"status": "unavailable", "failure_class": "PythonEnvironmentMissing"}
                continue
            environment = os.environ.copy()
            environment["EMBEDDING_PROVIDER"] = provider
            # Use the same batch shape to compare real model inputs and latency.
            environment["EMBEDDING_BATCH_SIZE"] = "8"
            environment.setdefault("EMBEDDING_LOCAL_FILES_ONLY", "true")
            command = [
                str(interpreter), str(Path(__file__).resolve()), "--worker",
                "--provider", provider, "--output", str(output_path),
            ]
            if args.debug:
                command.append("--debug-worker")
            completed = subprocess.run(command, cwd=BACKEND_DIR, env=environment, check=False)
            if completed.returncode or not output_path.is_file():
                children[provider] = {"status": "unavailable", "failure_class": "ChildProcessFailed"}
            else:
                children[provider] = json.loads(output_path.read_text(encoding="utf-8"))

    report = {
        "report_version": 1,
        "fixture_sources": ["benchmarks/semantic_cases.json", "benchmarks/accuracy_cases.json"],
        "comparison": _compare(children["sentence_transformers"], children["onnxruntime"]),
        "provider_details": children,
        "limitations": [
            "Synthetic fixtures are not a substitute for human-rated real-world evaluation.",
            "Memory measurements include Python and imported libraries in each isolated process.",
            "This script does not download models or alter benchmark expectations.",
        ],
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    comparison = report["comparison"]
    if comparison.get("status") != "measured":
        print("Embedding comparison unavailable.")
        for provider in ("sentence_transformers", "onnxruntime"):
            details = children[provider]
            diagnostic = details.get("diagnostic")
            if diagnostic:
                location = ":".join(
                    str(diagnostic[key]) for key in ("filename", "line")
                    if diagnostic.get(key) is not None
                )
                attribute = diagnostic.get("missing_attribute")
                suffix = f" attribute={attribute}" if attribute else ""
                print(
                    f"{provider}: stage={diagnostic['stage']} "
                    f"exception={diagnostic['exception_class']}{suffix} at {location} "
                    f"function={diagnostic.get('function')}"
                )
            elif details.get("failure_class"):
                print(f"{provider}: {details['failure_class']}")
    else:
        local_memory = comparison["local_memory_and_latency"]
        cloud_memory = comparison["cloud_memory_and_latency"]
        print("Embedding comparison measured.")
        print(
            "Dimensions: {local} local / {cloud} ONNX; cross-provider cosine "
            "mean={mean:.6f}, min={minimum:.6f}.".format(
                **comparison["embedding_dimensions"],
                mean=comparison["mean_cross_provider_cosine"],
                minimum=comparison["minimum_cross_provider_cosine"],
            )
        )
        print(
            "Complete semantic ordering: {local}/{count} local / {cloud}/{count} ONNX; "
            "token IDs match={tokens}; input tensors match={tensors}.".format(
                local=comparison["local_complete_order_count"],
                cloud=comparison["cloud_complete_order_count"],
                count=comparison["semantic_case_count"],
                tokens=comparison["token_ids_match"],
                tensors=comparison["model_input_tensors_match"],
            )
        )
        print(
            "Mean absolute final score difference: "
            f"{comparison['mean_absolute_matching_score_difference']} points."
        )
        print(
            "RSS startup/after-inference/peak MB (local, ONNX): "
            f"{local_memory['startup_rss_mb']}/{local_memory['after_first_inference_rss_mb']}/"
            f"{local_memory['peak_rss_mb']} and "
            f"{cloud_memory['startup_rss_mb']}/{cloud_memory['after_first_inference_rss_mb']}/"
            f"{cloud_memory['peak_rss_mb']}."
        )
    print(f"Full synthetic comparison report: {args.report}")
    return 0 if report["comparison"].get("status") == "measured" else 2


if __name__ == "__main__":
    raise SystemExit(main())
