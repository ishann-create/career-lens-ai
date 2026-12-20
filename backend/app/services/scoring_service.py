"""Configurable, deterministic scoring helpers for resume-job alignment."""
from dataclasses import dataclass
import math
from typing import Mapping

@dataclass(frozen=True)
class ScoreWeights:
    """Relative importance of each available scoring component."""
    required: float = 0.60
    preferred: float = 0.15
    semantic: float = 0.25

    def __post_init__(self) -> None:
        values = (self.required, self.preferred, self.semantic)
        if any(not math.isfinite(value) or value < 0 for value in values):
            raise ValueError("Scoring weights must be finite and non-negative.")
        if sum(values) <= 0:
            raise ValueError("At least one scoring weight must be positive.")

DEFAULT_WEIGHTS = ScoreWeights()

def cosine_similarity(first: object, second: object, expected_dimension: int | None = None) -> float:
    """Calculate cosine similarity after validating two embedding vectors."""
    import numpy as np

    left, right = np.asarray(first, dtype=np.float64), np.asarray(second, dtype=np.float64)
    if left.ndim != 1 or right.ndim != 1 or left.shape != right.shape or not left.size:
        raise ValueError("Embedding vectors must be non-empty 1D arrays of equal dimensions.")
    if expected_dimension is not None and left.size != expected_dimension:
        raise ValueError("Embedding vectors do not match the expected dimension.")
    if not np.isfinite(left).all() or not np.isfinite(right).all():
        raise ValueError("Embedding vectors must contain only finite values.")
    ln, rn = float(np.linalg.norm(left)), float(np.linalg.norm(right))
    if ln <= 1e-12 or rn <= 1e-12:
        raise ValueError("Embedding vectors must have non-zero norms.")
    return float(np.clip(np.dot(left, right) / (ln * rn), -1.0, 1.0))

def semantic_score_component(similarity: float) -> float:
    """Map raw cosine to the documented 0–100 scoring component."""
    if not math.isfinite(similarity) or not -1 <= similarity <= 1:
        raise ValueError("Cosine similarity must be finite and between -1 and 1.")
    return max(0.0, min(1.0, similarity)) * 100.0

def calculate_weighted_score(required_score: float | None, preferred_score: float | None,
                             semantic_score: float | None,
                             weights: ScoreWeights = DEFAULT_WEIGHTS) -> dict[str, object]:
    """Combine available 0–100 scores and proportionally normalize weights."""
    scores: Mapping[str, float | None] = {"required": required_score, "preferred": preferred_score,
                                         "semantic": semantic_score}
    configured = {"required": weights.required, "preferred": weights.preferred, "semantic": weights.semantic}
    for score in scores.values():
        if score is not None and (not math.isfinite(score) or not 0 <= score <= 100):
            raise ValueError("Available component scores must be between 0 and 100.")
    available = {name: score for name, score in scores.items() if score is not None and configured[name] > 0}
    total = sum(configured[name] for name in available)
    if total == 0:
        return {"overall_score": None, "score_status": "unavailable", "effective_weights": {}, "weighted_contributions": {}}
    effective = {name: configured[name] / total for name in available}
    contributions = {name: float(available[name]) * effective[name] for name in available}
    return {"overall_score": round(sum(contributions.values()), 2),
            "score_status": "complete" if len(available) == 3 else "partial",
            "effective_weights": effective,
            "weighted_contributions": {name: round(value, 2) for name, value in contributions.items()}}
