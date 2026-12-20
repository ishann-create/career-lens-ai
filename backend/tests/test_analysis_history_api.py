"""HTTP behavior and access controls for saved analysis history."""

from datetime import UTC, datetime
from dataclasses import replace
from math import ceil
from uuid import uuid4
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api import analyses as analyses_api
from app.main import app
from app.schemas.analysis_history import AnalysisHistoryItem, AnalysisHistoryPage
from workspace_auth import configure_workspace_client


def _sample_page(*, page=1, page_size=10):
    return AnalysisHistoryPage(
        items=[
            AnalysisHistoryItem(
                id=uuid4(),
                job_title="Synthetic Engineer",
                overall_match_score=82.5,
                required_skill_coverage=None,
                preferred_skill_coverage=70.0,
                created_at=datetime.now(UTC),
            )
        ],
        page=page,
        page_size=page_size,
        total_items=12,
        total_pages=ceil(12 / page_size),
        has_next=page < ceil(12 / page_size),
        has_previous=page > 1,
    )


def test_authenticated_history_returns_safe_paged_items(
    monkeypatch, authenticated_workspace
):
    result = _sample_page(page=2, page_size=5)
    service = Mock(return_value=result)
    monkeypatch.setattr(analyses_api, "get_analysis_history", service)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(
            f"/api/v1/analyses?page=2&page_size=5&user_id={uuid4()}"
        )

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["page"] == 2 and body["page_size"] == 5
    assert body["total_items"] == 12
    assert body["total_pages"] == ceil(body["total_items"] / body["page_size"])
    assert body["has_next"] is (body["page"] < body["total_pages"])
    item = body["items"][0]
    assert item["required_skill_coverage"] is None
    assert item["preferred_skill_coverage"] == 70.0
    assert not {
        "user_id", "resume_id", "password_hash", "session_token",
        "raw_resume", "job_description", "skill_snapshot", "score_details",
    } & item.keys()
    service.assert_called_once()
    assert service.call_args.kwargs["owner_id"] == authenticated_workspace.id
    assert service.call_args.kwargs["page"] == 2
    assert service.call_args.kwargs["page_size"] == 5
    assert authenticated_workspace._test_workspace_session.scalar_calls == 1


def test_history_requires_authentication(synthetic_csrf_environment):
    with TestClient(app) as client:
        response = client.get("/api/v1/analyses")

    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("query,page_size", [("", 10), ("?page_size=50", 50)])
def test_history_uses_default_or_maximum_page_size(
    query, page_size, monkeypatch, authenticated_workspace
):
    service = Mock(return_value=_sample_page(page=1, page_size=page_size))
    monkeypatch.setattr(analyses_api, "get_analysis_history", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/analyses{query}")
    assert response.status_code == 200
    assert response.json()["page"] == 1
    assert response.json()["page_size"] == page_size
    assert service.call_args.kwargs["page"] == 1
    assert service.call_args.kwargs["page_size"] == page_size


@pytest.mark.parametrize("query", ["?page=0", "?page_size=0", "?page_size=51"])
def test_history_rejects_invalid_pagination(
    query, monkeypatch, authenticated_workspace
):
    service = Mock()
    monkeypatch.setattr(analyses_api, "get_analysis_history", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/analyses{query}")
    assert response.status_code == 422
    service.assert_not_called()


def test_history_database_failure_is_sanitized_and_not_cached(
    monkeypatch, authenticated_workspace
):
    service = Mock(side_effect=OperationalError("synthetic sql", {}, Exception("hidden")))
    monkeypatch.setattr(analyses_api, "get_analysis_history", service)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get("/api/v1/analyses")
    assert response.status_code == 503
    assert response.json() == {
        "detail": "Analysis history is temporarily unavailable."
    }
    assert "synthetic sql" not in response.text
    assert response.headers["cache-control"] == "no-store"
    test_session = authenticated_workspace._test_workspace_session
    assert test_session.scalar_calls == 1  # Session lookup only; service failed before count/list.
    assert test_session.rollback_calls == 1


def test_history_reads_use_independent_budget_from_resume_analysis(
    monkeypatch, authenticated_workspace, synthetic_rate_limit_settings
):
    from app.security import rate_limit_dependencies

    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: replace(
            synthetic_rate_limit_settings,
            resume_ip_max=1,
            read_ip_max=5,
        ),
    )
    monkeypatch.setattr(analyses_api, "get_analysis_history", Mock(return_value=_sample_page()))

    with TestClient(app) as client:
        configure_workspace_client(client)
        first = client.get("/api/v1/analyses")
        second = client.get("/api/v1/analyses")

    assert first.status_code == 200
    assert second.status_code == 200
