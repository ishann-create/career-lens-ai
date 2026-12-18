"""Opt-in PostgreSQL tests for saved analysis detail ownership."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import UserSession
from app.repositories.analysis_types import ResumeMetadataInput
from app.security.tokens import generate_session_token, hash_session_token
from app.services.analysis_persistence_service import persist_analysis


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def test_saved_detail_is_retrievable_only_by_owning_session(
    auth_api_integration_context,
    database_session,
    synthetic_user,
    second_synthetic_user,
    synthetic_match_report,
):
    resume_metadata = ResumeMetadataInput(
        file_type="pdf", file_size_bytes=2048, page_count=2, word_count=200
    )
    own_analysis = persist_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_metadata=resume_metadata,
        match_report=synthetic_match_report,
    )
    other_analysis = persist_analysis(
        database_session,
        owner_id=second_synthetic_user.id,
        resume_metadata=resume_metadata,
        match_report=synthetic_match_report,
    )
    now = datetime.now(UTC)
    token = generate_session_token(settings=auth_api_integration_context.auth_settings)
    database_session.add(
        UserSession(
            user_id=synthetic_user.id,
            token_hash=hash_session_token(token),
            created_at=now,
            expires_at=now + timedelta(hours=1),
        )
    )
    database_session.flush()

    with TestClient(app) as client:
        client.cookies.set(
            auth_api_integration_context.auth_settings.session_cookie_name,
            token,
            path=auth_api_integration_context.auth_settings.cookie_path,
        )
        own_response = client.get(f"/api/v1/analyses/{own_analysis.analysis_id}")
        other_response = client.get(f"/api/v1/analyses/{other_analysis.analysis_id}")

    assert own_response.status_code == 200
    assert own_response.json()["id"] == str(own_analysis.analysis_id)
    assert own_response.json()["overall_score"] == synthetic_match_report.overall_score
    assert own_response.json()["scoring_version"] == synthetic_match_report.scoring_version
    assert own_response.headers["cache-control"] == "no-store"
    assert other_response.status_code == 404
    assert other_response.json() == {"detail": "Saved analysis not found."}
    assert other_response.headers["cache-control"] == "no-store"
    assert "user_id" not in own_response.json()
    assert "resume_id" not in own_response.json()
