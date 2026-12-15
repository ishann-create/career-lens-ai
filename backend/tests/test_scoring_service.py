"""Tests for transparent score math and vector validation."""
import math
import numpy as np
import pytest
from app.services.scoring_service import calculate_weighted_score, cosine_similarity, semantic_score_component

def test_exact_weighted_score_is_77():
    result = calculate_weighted_score(80, 60, 80)
    assert result["overall_score"] == 77.0
    assert result["score_status"] == "complete"
    assert result["weighted_contributions"] == {"required": 48.0, "preferred": 9.0, "semantic": 20.0}

def test_missing_component_weights_are_renormalized():
    result = calculate_weighted_score(50, None, None)
    assert result["overall_score"] == 50.0
    assert result["effective_weights"] == {"required": 1.0}
    assert result["score_status"] == "partial"

def test_zero_is_available_but_none_is_missing():
    result = calculate_weighted_score(0, None, 100)
    assert result["overall_score"] == 29.41
    assert set(result["effective_weights"]) == {"required", "semantic"}

def test_all_unavailable_returns_none():
    assert calculate_weighted_score(None, None, None)["overall_score"] is None

def test_cosine_examples_and_semantic_clamp():
    assert cosine_similarity([1, 0], [1, 0]) == 1
    assert cosine_similarity([1, 0], [0, 1]) == 0
    assert cosine_similarity([1, 0], [-1, 0]) == -1
    assert semantic_score_component(-0.2) == 0
    assert semantic_score_component(0.8) == 80

def test_cosine_rejects_bad_vectors():
    for left, right in (([0, 0], [1, 0]), ([1], [1, 0]), ([math.nan], [1])):
        with pytest.raises(ValueError):
            cosine_similarity(left, right)
