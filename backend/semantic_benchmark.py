"""Evaluate the configured local sentence-transformers model on synthetic pairs.

Run from ``backend`` with ``python semantic_benchmark.py``. No model is
downloaded: the application setting's local-files-only policy is respected.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
FIXTURE_PATH = BASE_DIR / "benchmarks" / "semantic_cases.json"
REPORT_PATH = BASE_DIR / "benchmark-results" / "semantic-report.json"
RELEVANCE_LABELS = ("relevant", "partial", "unrelated")


def _load_cases() -> list[dict[str, Any]]:
    cases = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or len(cases) < 20:
        raise ValueError("At least 20 independently labeled comparison groups are required.")
    identifiers = [case.get("id") for case in cases]
    if len(identifiers) != len(set(identifiers)) or any(not item for item in identifiers):
        raise ValueError("Semantic case identifiers must be present and unique.")
    required = {"job", *RELEVANCE_LABELS}
    if any(not required.issubset(case) for case in cases):
        raise ValueError("Every semantic case must contain a job and three labeled candidates.")
    return cases


def evaluate(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Score all labeled texts in one batch with the configured real model."""
    from app.ai.embedding_service import generate_embeddings, get_embedding_settings
    from app.services.scoring_service import cosine_similarity

    settings = get_embedding_settings()
    texts: list[str] = []
    positions: list[tuple[int, str]] = []
    for case_index, case in enumerate(cases):
        texts.append(case["job"])
        positions.append((case_index, "job"))
        for label in RELEVANCE_LABELS:
            texts.append(case[label])
            positions.append((case_index, label))

    embeddings = generate_embeddings(texts, settings=settings)
    vectors: dict[tuple[int, str], Any] = dict(zip(positions, embeddings, strict=True))
    case_scores: list[dict[str, Any]] = []
    category_totals = {label: 0.0 for label in RELEVANCE_LABELS}
    category_counts = {label: 0 for label in RELEVANCE_LABELS}
    relevant_unrelated_wins = 0
    complete_order_wins = 0

    for index, case in enumerate(cases):
        job_vector = vectors[(index, "job")]
        similarities = {
            label: cosine_similarity(job_vector, vectors[(index, label)])
            for label in RELEVANCE_LABELS
        }
        relevant_unrelated_wins += similarities["relevant"] > similarities["unrelated"]
        complete_order_wins += (
            similarities["relevant"] > similarities["partial"] > similarities["unrelated"]
        )
        for label, similarity in similarities.items():
            category_totals[label] += similarity
            category_counts[label] += 1
        case_scores.append({
            "case_id": case["id"],
            "dimension": case["dimension"],
            "similarity": similarities,
            "relevant_ranked_above_unrelated": similarities["relevant"] > similarities["unrelated"],
            "complete_expected_order": similarities["relevant"] > similarities["partial"] > similarities["unrelated"],
        })

    return {
        "status": "measured",
        "model_name": settings.model_name,
        "configuration": {
            "device": settings.device,
            "local_files_only": settings.local_files_only,
            "batch_size": settings.batch_size,
            "max_sequence_length": settings.max_sequence_length,
            "comparison_groups": len(cases),
            "universal_threshold_used": False,
        },
        "relevant_vs_unrelated_ranking_accuracy": relevant_unrelated_wins / len(cases),
        "complete_three_way_order_accuracy": complete_order_wins / len(cases),
        "average_similarity_by_relevance": {
            label: category_totals[label] / category_counts[label]
            for label in RELEVANCE_LABELS
        },
        "failed_comparison_ids": [
            item["case_id"] for item in case_scores if not item["relevant_ranked_above_unrelated"]
        ],
        "failed_complete_order_ids": [
            item["case_id"] for item in case_scores if not item["complete_expected_order"]
        ],
        "case_scores": case_scores,
    }


def _unavailable_result(cases: list[dict[str, Any]], error: Exception) -> dict[str, Any]:
    """Return a sanitized unavailable state without pretending inference ran."""
    return {
        "status": "unavailable",
        "model_name": os.environ.get(
            "EMBEDDING_MODEL_NAME",
            "sentence-transformers/all-MiniLM-L6-v2 (application default)",
        ).strip(),
        "configuration": {
            "device": os.environ.get("EMBEDDING_DEVICE", "cpu (application default)"),
            "local_files_only": os.environ.get("EMBEDDING_LOCAL_FILES_ONLY", "true (application default)"),
            "batch_size": os.environ.get("EMBEDDING_BATCH_SIZE", "16 (application default)"),
            "max_sequence_length": "application model setting unavailable",
            "comparison_groups": len(cases),
            "universal_threshold_used": False,
        },
        "failure_class": type(error).__name__,
        "message": "The configured local embedding model or its runtime dependencies are unavailable.",
    }


def main() -> int:
    cases = _load_cases()
    try:
        from app.ai.embedding_service import EmbeddingServiceError
    except ImportError as error:
        result = _unavailable_result(cases, error)
    else:
        try:
            result = evaluate(cases)
        except (EmbeddingServiceError, ImportError, ValueError) as error:
            result = _unavailable_result(cases, error)
    report = {
        "report_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "fixture_source": "manually labeled synthetic comparison groups",
        "dataset_case_count": len(cases),
        "evaluation": result,
        "limitations": [
            "Cosine similarity is evaluated for ranking only; no universal acceptance threshold is implied.",
            "The small synthetic set does not establish performance on real resumes or job descriptions.",
        ],
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Synthetic comparison groups: {len(cases)}")
    print(f"Configured embedding model: {result['model_name']}")
    if result["status"] == "measured":
        print(f"Relevant over unrelated ranking: {result['relevant_vs_unrelated_ranking_accuracy']:.3f}")
        print(f"Complete relevant/partial/unrelated ordering: {result['complete_three_way_order_accuracy']:.3f}")
        for label, average in result["average_similarity_by_relevance"].items():
            print(f"Average {label} similarity: {average:.4f}")
        print("Failed comparisons: " + (", ".join(result["failed_comparison_ids"]) or "none"))
        print("Failed complete ordering: " + (", ".join(result["failed_complete_order_ids"]) or "none"))
    else:
        print(f"Semantic benchmark unavailable: {result['failure_class']}")
    print(f"Structured report: {REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
