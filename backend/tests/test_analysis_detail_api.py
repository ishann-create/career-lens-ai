"""HTTP authorization and serialization for a saved analysis detail."""

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import analyses as analyses_api
from app.main import app
from app.repositories.analysis_types import AnalysisCreateData
from app.services import saved_analysis_service
from app.services.saved_analysis_service import SavedAnalysisUnavailable
from workspace_auth import configure_workspace_client


def _stored_row(data: AnalysisCreateData, analysis_id):
    return SimpleNamespace(
        id=analysis_id,
        created_at=datetime.now(UTC),
        target_job_title=data.target_job_title,
        overall_score=data.overall_score,
        score_status=data.score_status,
        scoring_version=data.scoring_version,
        snapshot_version=data.snapshot_version,
        required_skill_coverage=data.required_skill_coverage,
        preferred_skill_coverage=data.preferred_skill_coverage,
        semantic_similarity=data.semantic_similarity,
        semantic_component=data.semantic_component,
        skill_snapshot=data.skill_snapshot.model_dump(mode="python"),
        score_details=data.score_details.model_dump(mode="python"),
        analysis_metadata=data.analysis_metadata.model_dump(mode="python"),
    )


def test_authenticated_detail_returns_validated_snapshot_and_no_store(
    monkeypatch, authenticated_workspace, sample_analysis_data
):
    analysis_id = uuid4()
    lookup = Mock(return_value=_stored_row(sample_analysis_data, analysis_id))
    monkeypatch.setattr(saved_analysis_service, "get_analysis_for_owner", lookup)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/analyses/{analysis_id}")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["id"] == str(analysis_id)
    assert body["overall_score"] == sample_analysis_data.overall_score
    assert body["scoring_version"] == sample_analysis_data.scoring_version
    assert body["snapshot_version"] == 1
    assert body["matched_required_skills"] == ["Python"]
    assert body["missing_required_skills"] == ["PostgreSQL"]
    assert body["skill_gap_analysis"]
    assert not {
        "user_id", "resume_id", "filename", "password_hash", "session_token",
        "resume_text", "job_description", "embedding_vector", "score_details_raw",
    } & body.keys()
    lookup.assert_called_once_with(
        authenticated_workspace._test_workspace_session,
        analysis_id=analysis_id,
        owner_id=authenticated_workspace.id,
    )


def test_detail_requires_authentication_and_malformed_uuid_is_422(
    synthetic_csrf_environment,
    synthetic_rate_limit_settings,
    monkeypatch,
    authenticated_workspace,
):
    from app.security import rate_limit_dependencies

    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )
    with TestClient(app) as client:
        anonymous = client.get(f"/api/v1/analyses/{uuid4()}")
        configure_workspace_client(client)
        malformed = client.get("/api/v1/analyses/not-a-uuid")

    assert anonymous.status_code == 401
    assert anonymous.headers["cache-control"] == "no-store"
    assert malformed.status_code == 422


def test_missing_and_non_owned_analysis_have_identical_sanitized_404(
    monkeypatch, authenticated_workspace
):
    service = Mock(side_effect=saved_analysis_service.SavedAnalysisNotFound)
    monkeypatch.setattr(analyses_api, "get_saved_analysis_detail", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        missing = client.get(f"/api/v1/analyses/{uuid4()}")
        non_owned = client.get(f"/api/v1/analyses/{uuid4()}")

    assert missing.status_code == non_owned.status_code == 404
    assert missing.json() == non_owned.json() == {
        "detail": "Saved analysis not found."
    }
    assert missing.headers["cache-control"] == "no-store"
    assert non_owned.headers["cache-control"] == "no-store"
    assert service.call_count == 2


def test_unsupported_snapshot_returns_controlled_error(
    monkeypatch, authenticated_workspace
):
    service = Mock(side_effect=SavedAnalysisUnavailable("raw private detail"))
    monkeypatch.setattr(analyses_api, "get_saved_analysis_detail", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/analyses/{uuid4()}")
    assert response.status_code == 500
    assert response.json() == {"detail": "Saved analysis is unavailable."}
    assert "raw private detail" not in response.text
    assert response.headers["cache-control"] == "no-store"


def test_detail_database_failure_rolls_back_and_is_sanitized(
    monkeypatch, authenticated_workspace
):
    service = Mock(
        side_effect=OperationalError("sensitive SQL", {}, Exception("private cause"))
    )
    monkeypatch.setattr(analyses_api, "get_saved_analysis_detail", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/analyses/{uuid4()}")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "Analysis history is temporarily unavailable."
    }
    assert "sensitive SQL" not in response.text
    assert "private cause" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert authenticated_workspace._test_workspace_session.rollback_calls == 1
