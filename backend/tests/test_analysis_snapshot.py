import json

import pytest

from app.services.analysis_snapshots import (
    SNAPSHOT_VERSION,
    InvalidAnalysisSnapshot,
    build_analysis_create_data,
)


def test_snapshot_maps_supported_report_fields_and_json_serializes(synthetic_match_report):
    snapshot = build_analysis_create_data(synthetic_match_report)
    payload = snapshot.model_dump(mode="json")

    assert snapshot.snapshot_version == SNAPSHOT_VERSION == 1
    assert snapshot.scoring_version == synthetic_match_report.scoring_version
    assert snapshot.overall_score == synthetic_match_report.overall_score
    assert snapshot.skill_snapshot.matched_required_skills == ["Python"]
    assert snapshot.skill_snapshot.missing_required_skills == ["PostgreSQL"]
    assert snapshot.analysis_metadata.experience.evaluated is False
    assert snapshot.analysis_metadata.embedding.available is False
    assert payload["semantic_similarity"] is None
    assert json.loads(json.dumps(payload, allow_nan=False)) == payload


def test_snapshot_excludes_filename_resume_content_and_embedding_vectors(
    synthetic_match_report,
):
    # An extra sensitive-looking source field is ignored by the explicit mapper.
    report = synthetic_match_report.model_copy(
        update={"filename": "Rahul-Sharma-resume.pdf"}
    )
    snapshot_json = json.dumps(
        build_analysis_create_data(report).model_dump(mode="json")
    )

    assert "Rahul-Sharma" not in snapshot_json
    assert "filename" not in snapshot_json
    assert "resume_text" not in snapshot_json
    assert "job_description" not in snapshot_json
    assert "embedding_vector" not in snapshot_json


def test_snapshot_copies_nested_values_independently(synthetic_match_report):
    snapshot = build_analysis_create_data(synthetic_match_report)
    synthetic_match_report.candidate_skills.append("Unexpected mutation")
    synthetic_match_report.skill_gap_analysis.relevant_strengths.append("Mutated")

    assert "Unexpected mutation" not in snapshot.skill_snapshot.candidate_skills
    assert "Mutated" not in snapshot.skill_snapshot.skill_gap_analysis.relevant_strengths


@pytest.mark.parametrize("score", [101, -1, float("nan"), float("inf"), -float("inf")])
def test_snapshot_rejects_out_of_range_and_non_finite_scores(
    synthetic_match_report, score
):
    malformed_report = synthetic_match_report.model_copy(
        update={"overall_score": score}
    )

    with pytest.raises(InvalidAnalysisSnapshot):
        build_analysis_create_data(malformed_report)


def test_snapshot_requires_a_validated_match_response(sample_analysis_data):
    with pytest.raises(InvalidAnalysisSnapshot):
        build_analysis_create_data(sample_analysis_data)


def test_snapshot_rejects_non_finite_nested_skill_gap_metric(synthetic_match_report):
    from app.schemas.skill_gap import CategoryGap

    malformed_gap = synthetic_match_report.skill_gap_analysis.model_copy(
        update={
            "category_analysis": {
                "required": CategoryGap(
                    total_job_skills=1,
                    matched_skills=[],
                    missing_skills=["Python"],
                    coverage_percentage=float("nan"),
                )
            }
        }
    )
    malformed_report = synthetic_match_report.model_copy(
        update={"skill_gap_analysis": malformed_gap}
    )

    with pytest.raises(InvalidAnalysisSnapshot):
        build_analysis_create_data(malformed_report)


def test_snapshot_rejects_unapproved_score_detail_keys(synthetic_match_report):
    malformed_report = synthetic_match_report.model_copy(
        update={"effective_weights": {"resume_text": 1.0}}
    )

    with pytest.raises(InvalidAnalysisSnapshot):
        build_analysis_create_data(malformed_report)
