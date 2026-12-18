"""Opt-in PostgreSQL checks for owner-isolated history pagination."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models import Analysis, Resume, UserSession
from app.security.tokens import generate_session_token, hash_session_token


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def _analysis(owner_id, resume_id, *, title, score, created_at):
    return Analysis(
        user_id=owner_id,
        resume_id=resume_id,
        target_job_title=title,
        overall_score=score,
        score_status="complete" if score is not None else "partial",
        required_skill_coverage=None,
        preferred_skill_coverage=65.0,
        semantic_similarity=None,
        semantic_component=None,
        scoring_version="integration-history-v1",
        snapshot_version=1,
        skill_snapshot={"synthetic": True},
        score_details={"synthetic": True},
        analysis_metadata={"synthetic": True},
        created_at=created_at,
    )


def test_history_api_is_owner_scoped_ordered_and_database_paginated(
    auth_api_integration_context,
    database_session,
    synthetic_user,
    second_synthetic_user,
    synthetic_analysis,
):
    now = datetime.now(UTC)
    synthetic_analysis.created_at = now + timedelta(days=1)
    database_session.flush()
    own_resume = database_session.query(Resume).filter_by(user_id=synthetic_user.id).one()
    other_resume = Resume(
        user_id=second_synthetic_user.id,
        original_filename="Resume upload",
        file_type="pdf",
        file_size_bytes=1024,
        page_count=1,
        word_count=100,
    )
    database_session.add(other_resume)
    database_session.flush()

    older = _analysis(
        synthetic_user.id,
        own_resume.id,
        title="Older synthetic role",
        score=None,
        created_at=now - timedelta(days=2),
    )
    newer = _analysis(
        synthetic_user.id,
        own_resume.id,
        title="Newer synthetic role",
        score=91.0,
        created_at=now - timedelta(days=1),
    )
    other = _analysis(
        second_synthetic_user.id,
        other_resume.id,
        title="Other user's private role",
        score=44.0,
        created_at=now,
    )
    database_session.add_all([older, newer, other])
    database_session.flush()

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
        first = client.get("/api/v1/analyses?page_size=2")
        second = client.get("/api/v1/analyses?page=2&page_size=2")
        outside = client.get("/api/v1/analyses?page=3&page_size=2")

    assert first.status_code == second.status_code == outside.status_code == 200
    first_body = first.json()
    second_body = second.json()
    assert first_body["total_items"] == 3
    assert [item["job_title"] for item in first_body["items"]] == [
        synthetic_analysis.target_job_title,
        "Newer synthetic role",
    ]
    assert [item["id"] for item in first_body["items"]] == [
        str(synthetic_analysis.id),
        str(newer.id),
    ]
    assert [item["job_title"] for item in second_body["items"]] == [
        "Older synthetic role"
    ]
    assert [item["id"] for item in second_body["items"]] == [str(older.id)]
    assert outside.json()["items"] == []
    assert first_body["items"][0]["overall_match_score"] == 82.5
    assert first_body["items"][1]["overall_match_score"] == 91.0
    assert second_body["items"][0]["overall_match_score"] is None
    assert "Other user's private role" not in first.text + second.text + outside.text
    for item in first_body["items"] + second_body["items"]:
        assert not {"user_id", "resume_id", "skill_snapshot", "score_details"} & item.keys()
