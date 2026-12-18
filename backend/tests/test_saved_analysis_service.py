"""Validated decoding for one saved analysis report."""

from datetime import UTC, datetime
import json
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest

from app.services import saved_analysis_service
from app.services.saved_analysis_service import (
    SavedAnalysisNotFound,
    SavedAnalysisUnavailable,
)
from app.services.analysis_snapshots import build_analysis_create_data


def _stored_analysis(data, *, snapshot_version=1, **overrides):
    values = {
        "id": uuid4(),
        "created_at": datetime.now(UTC),
        "target_job_title": data.target_job_title,
        "overall_score": data.overall_score,
        "score_status": data.score_status,
        "scoring_version": data.scoring_version,
        "snapshot_version": snapshot_version,
        "required_skill_coverage": data.required_skill_coverage,
        "preferred_skill_coverage": data.preferred_skill_coverage,
        "semantic_similarity": data.semantic_similarity,
        "semantic_component": data.semantic_component,
        "skill_snapshot": data.skill_snapshot.model_dump(mode="python"),
        "score_details": data.score_details.model_dump(mode="python"),
        "analysis_metadata": data.analysis_metadata.model_dump(mode="python"),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_saved_analysis_detail_decodes_v1_allowlist_without_changing_scores(
    monkeypatch, sample_analysis_data
):
    owner_id, analysis_id = uuid4(), uuid4()
    stored = _stored_analysis(sample_analysis_data, id=analysis_id)
    lookup = Mock(return_value=stored)
    monkeypatch.setattr(saved_analysis_service, "get_analysis_for_owner", lookup)
    session = Mock()

    response = saved_analysis_service.get_saved_analysis_detail(
        session, analysis_id=analysis_id, owner_id=owner_id
    )

    lookup.assert_called_once_with(session, analysis_id=analysis_id, owner_id=owner_id)
    assert response.id == analysis_id
    assert response.overall_score == sample_analysis_data.overall_score
    assert response.required_skill_coverage == sample_analysis_data.required_skill_coverage
    assert response.preferred_skill_coverage is None
    assert response.semantic_similarity is None
    assert response.scoring_version == sample_analysis_data.scoring_version
    assert response.snapshot_version == 1
    assert response.matched_required_skills == ["Python"]
    assert response.missing_required_skills == ["PostgreSQL"]
    assert response.skill_gap_analysis is not None
    assert response.effective_weights == {"required": 0.7, "preferred": 0.3}
    serialized = response.model_dump_json()
    assert "resume_text" not in serialized
    assert "job_description" not in serialized
    assert "embedding_vector" not in serialized
    assert "filename" not in response.model_dump()
    session.commit.assert_not_called()
    session.add.assert_not_called()


def test_production_snapshot_builder_round_trips_through_detail_decoder(
    monkeypatch, synthetic_match_report
):
    """Exercise the actual writer, JSONB-like serialization, and reader path."""
    owner_id = uuid4()
    analysis_id = uuid4()
    created_at = datetime.now(UTC)
    written = build_analysis_create_data(synthetic_match_report)
    # PostgreSQL JSONB stores JSON-compatible values, not Python model objects.
    stored_json = json.loads(json.dumps(written.model_dump(mode="json")))
    stored = SimpleNamespace(
        id=analysis_id,
        created_at=created_at,
        **stored_json,
    )
    lookup = Mock(return_value=stored)
    monkeypatch.setattr(saved_analysis_service, "get_analysis_for_owner", lookup)

    result = saved_analysis_service.get_saved_analysis_detail(
        Mock(), analysis_id=analysis_id, owner_id=owner_id
    )

    assert result.id == analysis_id
    assert result.created_at == created_at
    assert result.overall_score == synthetic_match_report.overall_score
    assert result.required_skill_coverage == synthetic_match_report.required_skill_coverage
    assert result.preferred_skill_coverage == synthetic_match_report.preferred_skill_coverage
    assert result.semantic_similarity == synthetic_match_report.semantic_similarity
    assert result.semantic_component == synthetic_match_report.semantic_component
    assert result.score_status == synthetic_match_report.score_status
    assert result.scoring_version == synthetic_match_report.scoring_version
    assert result.snapshot_version == written.snapshot_version
    assert result.job_title == synthetic_match_report.job_title
    assert result.candidate_skills == synthetic_match_report.candidate_skills
    assert result.required_skills == synthetic_match_report.required_skills
    assert result.preferred_skills == synthetic_match_report.preferred_skills
    assert result.unclassified_skills == synthetic_match_report.unclassified_skills
    assert result.matched_required_skills == synthetic_match_report.matched_required_skills
    assert result.missing_required_skills == synthetic_match_report.missing_required_skills
    assert result.matched_preferred_skills == synthetic_match_report.matched_preferred_skills
    assert result.missing_preferred_skills == synthetic_match_report.missing_preferred_skills
    assert result.matched_unclassified_skills == synthetic_match_report.matched_unclassified_skills
    assert result.missing_unclassified_skills == synthetic_match_report.missing_unclassified_skills
    assert result.additional_candidate_skills == synthetic_match_report.additional_candidate_skills
    assert result.total_matched_unique_skills == synthetic_match_report.total_matched_unique_skills
    assert result.skill_gap_analysis == synthetic_match_report.skill_gap_analysis
    assert result.effective_weights == synthetic_match_report.effective_weights
    assert result.weighted_contributions == synthetic_match_report.weighted_contributions
    assert result.experience.model_dump() == synthetic_match_report.experience.model_dump()
    assert result.embedding.model_dump() == synthetic_match_report.embedding.model_dump()
    assert result.warnings == synthetic_match_report.warnings
    assert result.disclaimer == synthetic_match_report.disclaimer


def test_saved_analysis_detail_preserves_empty_skill_lists_and_nullable_values(
    monkeypatch, sample_analysis_data
):
    empty_snapshot = sample_analysis_data.skill_snapshot.model_copy(
        update={
            "candidate_skills": [],
            "matched_required_skills": [],
            "missing_required_skills": [],
            "matched_preferred_skills": [],
            "missing_preferred_skills": [],
        }
    )
    data = sample_analysis_data.model_copy(
        update={
            "overall_score": None,
            "required_skill_coverage": None,
            "preferred_skill_coverage": None,
            "semantic_similarity": None,
            "semantic_component": None,
            "skill_snapshot": empty_snapshot,
        }
    )
    monkeypatch.setattr(
        saved_analysis_service,
        "get_analysis_for_owner",
        Mock(return_value=_stored_analysis(data)),
    )

    result = saved_analysis_service.get_saved_analysis_detail(
        Mock(), analysis_id=uuid4(), owner_id=uuid4()
    )

    assert result.overall_score is None
    assert result.required_skill_coverage is None
    assert result.preferred_skill_coverage is None
    assert result.semantic_similarity is None
    assert result.candidate_skills == []
    assert result.matched_required_skills == []


def test_missing_or_non_owned_analysis_uses_one_not_found_service_error(
    monkeypatch, sample_analysis_data
):
    owner_id, analysis_id = uuid4(), uuid4()
    lookup = Mock(return_value=None)
    monkeypatch.setattr(saved_analysis_service, "get_analysis_for_owner", lookup)
    session = Mock()

    with pytest.raises(SavedAnalysisNotFound):
        saved_analysis_service.get_saved_analysis_detail(
            session, analysis_id=analysis_id, owner_id=owner_id
        )

    lookup.assert_called_once_with(session, analysis_id=analysis_id, owner_id=owner_id)


@pytest.mark.parametrize(
    "snapshot_version,field_changes",
    [
        (2, {}),
        (1, {"skill_snapshot": {"candidate_skills": ["Python"]}}),
        (1, {"score_details": {"resume_text": "unapproved"}}),
        (1, {"overall_score": 101}),
    ],
)
def test_unsupported_or_malformed_snapshot_fails_closed(
    monkeypatch, sample_analysis_data, snapshot_version, field_changes
):
    stored = _stored_analysis(
        sample_analysis_data,
        snapshot_version=snapshot_version,
        **field_changes,
    )
    monkeypatch.setattr(
        saved_analysis_service,
        "get_analysis_for_owner",
        Mock(return_value=stored),
    )

    with pytest.raises(SavedAnalysisUnavailable):
        saved_analysis_service.get_saved_analysis_detail(
            Mock(), analysis_id=stored.id, owner_id=uuid4()
        )
