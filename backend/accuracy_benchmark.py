"""Run the synthetic extraction and matching reliability benchmark.

Run from ``backend`` with ``python accuracy_benchmark.py``. The fixtures are
manually labeled and live in ``benchmarks/accuracy_cases.json``. Reports only
contain synthetic case identifiers, skill labels, and aggregate metrics.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent
FIXTURE_PATH = BASE_DIR / "benchmarks" / "accuracy_cases.json"
DEFAULT_REPORT_PATH = BASE_DIR / "benchmark-results" / "accuracy-report.json"


def _skill_set(values: list[str]) -> set[str]:
    """Compare catalog labels without making capitalization a benchmark error."""
    return {value.casefold() for value in values}


def _counts(expected: set[str], actual: set[str]) -> dict[str, Any]:
    """Calculate micro metrics for a single canonical-skill comparison."""
    true_positive = len(expected & actual)
    false_positive = sorted(actual - expected)
    false_negative = sorted(expected - actual)
    precision = true_positive / len(actual) if actual else (1.0 if not expected else 0.0)
    recall = true_positive / len(expected) if expected else (1.0 if not actual else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }


def _micro_metrics(expected: set[str], actual: set[str]) -> dict[str, Any]:
    """Return aggregate metrics and stable, sorted error labels."""
    return _counts(expected, actual)


def _load_cases() -> list[dict[str, Any]]:
    with FIXTURE_PATH.open("r", encoding="utf-8") as fixture_file:
        cases = json.load(fixture_file)
    if not isinstance(cases, list) or len(cases) < 30:
        raise ValueError("The manually labeled fixture set must contain at least 30 cases.")
    identifiers = [case.get("id") for case in cases]
    if any(not isinstance(identifier, str) for identifier in identifiers):
        raise ValueError("Every benchmark case needs a string identifier.")
    if len(identifiers) != len(set(identifiers)):
        raise ValueError("Benchmark case identifiers must be unique.")
    return cases


def _evaluate_extraction(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate the production skill extractor against manual resume labels."""
    from app.services.skill_extractor import extract_skills

    expected_all: set[str] = set()
    actual_all: set[str] = set()
    alias_expected: set[str] = set()
    alias_actual: set[str] = set()
    case_failures: list[dict[str, Any]] = []
    for case in cases:
        expected = _skill_set(case["expected_resume"])
        actual = _skill_set(extract_skills(case["resume"])["all_skills"])
        expected_all.update(f"{case['id']}::{skill}" for skill in expected)
        actual_all.update(f"{case['id']}::{skill}" for skill in actual)
        if "alias" in case["profile"] or "spelling" in case["profile"]:
            alias_expected.update(f"{case['id']}::{skill}" for skill in expected)
            alias_actual.update(f"{case['id']}::{skill}" for skill in actual)
        if expected != actual:
            case_failures.append({
                "case_id": case["id"],
                "false_positives": sorted(actual - expected),
                "false_negatives": sorted(expected - actual),
            })
    metrics = _micro_metrics(expected_all, actual_all)
    alias_metrics = _micro_metrics(alias_expected, alias_actual)
    return {
        "status": "measured",
        "micro": metrics,
        "alias_cases_micro": alias_metrics,
        "exact_case_matches": len(cases) - len(case_failures),
        "case_count": len(cases),
        "failed_cases": case_failures,
    }


def _evaluate_classification(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Evaluate production required/preferred classification against labels."""
    from app.services.job_analyzer import classify_skill_requirements
    from app.services.skill_extractor import extract_skills
    from app.services.text_preprocessor import clean_resume_text

    expected_required: set[str] = set()
    actual_required: set[str] = set()
    expected_preferred: set[str] = set()
    actual_preferred: set[str] = set()
    failures: list[dict[str, Any]] = []
    for case in cases:
        description = clean_resume_text(case["job"])
        skills = extract_skills(description)
        required, preferred, _unclassified = classify_skill_requirements(
            description,
            skills["all_skills"],
        )
        er, ar = _skill_set(case["expected_required"]), _skill_set(required)
        ep, ap = _skill_set(case["expected_preferred"]), _skill_set(preferred)
        expected_required.update(f"{case['id']}::{skill}" for skill in er)
        actual_required.update(f"{case['id']}::{skill}" for skill in ar)
        expected_preferred.update(f"{case['id']}::{skill}" for skill in ep)
        actual_preferred.update(f"{case['id']}::{skill}" for skill in ap)
        if er != ar or ep != ap:
            expected_unclassified = _skill_set(skills["all_skills"]) - er - ep
            actual_unclassified = _skill_set(_unclassified)
            failures.append({
                "case_id": case["id"],
                "expected_required": sorted(er),
                "actual_required": sorted(ar),
                "required_false_positives": sorted(ar - er),
                "required_false_negatives": sorted(er - ar),
                "expected_preferred": sorted(ep),
                "actual_preferred": sorted(ap),
                "preferred_false_positives": sorted(ap - ep),
                "preferred_false_negatives": sorted(ep - ap),
                "expected_unclassified": sorted(expected_unclassified),
                "actual_unclassified": sorted(actual_unclassified),
            })
    return {
        "status": "measured",
        "required": _micro_metrics(expected_required, actual_required),
        "preferred": _micro_metrics(expected_preferred, actual_preferred),
        "exact_case_matches": len(cases) - len(failures),
        "case_count": len(cases),
        "failed_cases": failures,
    }


def _evaluate_scoring() -> dict[str, Any]:
    """Check score boundaries, null handling, and component arithmetic."""
    from app.services.scoring_service import calculate_weighted_score

    scenarios = {
        "zero_components": calculate_weighted_score(0.0, 0.0, 0.0),
        "maximum_components": calculate_weighted_score(100.0, 100.0, 100.0),
        "required_only": calculate_weighted_score(40.0, None, None),
        "no_components": calculate_weighted_score(None, None, None),
    }
    consistency_checks: dict[str, bool] = {}
    for name, result in scenarios.items():
        value = result["overall_score"]
        contributions = result["weighted_contributions"]
        consistency_checks[name] = (
            (value is None and not contributions)
            or (
                isinstance(value, (int, float))
                and math.isfinite(value)
                and 0 <= value <= 100
                and math.isclose(sum(contributions.values()), value, abs_tol=0.011)
                and math.isclose(sum(result["effective_weights"].values()), 1.0, abs_tol=1e-9)
            )
        )
    return {
        "status": "measured",
        "checks": consistency_checks,
        "all_checks_passed": all(consistency_checks.values()),
        "notes": "Checks the production weighted-score helper; it does not measure embedding quality.",
    }


def build_report(cases: list[dict[str, Any]]) -> dict[str, Any]:
    """Run available evaluations and keep unavailable stages explicit."""
    report: dict[str, Any] = {
        "report_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "dataset": {
            "case_count": len(cases),
            "case_ids": [case["id"] for case in cases],
            "source": "manually labeled synthetic fixtures",
        },
        "evaluations": {},
        "limitations": [],
    }
    for name, evaluator in (
        ("skill_extraction", _evaluate_extraction),
        ("requirement_classification", _evaluate_classification),
    ):
        try:
            report["evaluations"][name] = evaluator(cases)
        except ImportError as error:
            report["evaluations"][name] = {
                "status": "unavailable",
                "dependency_error_class": type(error).__name__,
            }
            report["limitations"].append(f"{name} could not run because an application dependency is unavailable.")
    try:
        report["evaluations"]["score_reliability"] = _evaluate_scoring()
    except ImportError as error:
        report["evaluations"]["score_reliability"] = {
            "status": "unavailable",
            "dependency_error_class": type(error).__name__,
        }
        report["limitations"].append("Score reliability checks could not run because an application dependency is unavailable.")

    if "semantic_similarity" not in report["evaluations"]:
        report["evaluations"]["semantic_similarity"] = {
            "status": "not_evaluated",
            "reason": "The deterministic benchmark does not download or require an embedding model.",
        }
    return report


def _print_summary(report: dict[str, Any]) -> None:
    print(f"Synthetic benchmark cases: {report['dataset']['case_count']}")
    extraction = report["evaluations"]["skill_extraction"]
    if extraction["status"] == "measured":
        metrics = extraction["micro"]
        print(
            "Extraction precision: {precision:.3f} | recall: {recall:.3f} | F1: {f1:.3f}".format(**metrics)
        )
        print(f"Extraction false positives: {len(metrics['false_positive'])}; false negatives: {len(metrics['false_negative'])}")
        print("Extraction failed cases: " + (", ".join(item["case_id"] for item in extraction["failed_cases"]) or "none"))
    else:
        print("Extraction metrics: unavailable (application dependency missing)")

    classification = report["evaluations"]["requirement_classification"]
    if classification["status"] == "measured":
        for label in ("required", "preferred"):
            value = classification[label]
            print(
                f"{label.title()} classification precision: {value['precision']:.3f} | "
                f"recall: {value['recall']:.3f} | F1: {value['f1']:.3f}"
            )
        print("Classification failed cases: " + (", ".join(item["case_id"] for item in classification["failed_cases"]) or "none"))
    else:
        print("Requirement classification: unavailable (application dependency missing)")

    scoring = report["evaluations"]["score_reliability"]
    if scoring["status"] == "measured":
        print("Score calculation consistency: " + ("passed" if scoring["all_checks_passed"] else "failed"))
    else:
        print("Score calculation consistency: unavailable (application dependency missing)")
    print("Semantic similarity: not evaluated by this offline runner")
    for limitation in report["limitations"]:
        print(f"Known limitation: {limitation}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_REPORT_PATH)
    args = parser.parse_args()
    cases = _load_cases()
    report = build_report(cases)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    _print_summary(report)
    print(f"Structured report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
