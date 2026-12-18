"""Authentication, CSRF, and HTTP behavior for deleting one saved analysis."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import analyses as analyses_api
from app.main import app
from app.services.analysis_deletion_service import AnalysisDeletionUnavailable
from workspace_auth import configure_workspace_client


def test_successful_delete_returns_empty_204_and_no_store(
    monkeypatch, authenticated_workspace
):
    analysis_id = uuid4()
    deletion = Mock(return_value=True)
    monkeypatch.setattr(analyses_api, "delete_saved_analysis", deletion)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.delete(f"/api/v1/analyses/{analysis_id}")

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    deletion.assert_called_once_with(
        authenticated_workspace._test_workspace_session,
        analysis_id=analysis_id,
        owner_id=authenticated_workspace.id,
    )


@pytest.mark.parametrize("csrf_failure", ["missing", "invalid", "untrusted_origin"])
def test_delete_rejects_invalid_csrf_authorization(
    csrf_failure, monkeypatch, authenticated_workspace
):
    deletion = Mock(return_value=True)
    monkeypatch.setattr(analyses_api, "delete_saved_analysis", deletion)
    with TestClient(app) as client:
        configure_workspace_client(client)
        if csrf_failure == "missing":
            client.cookies.delete("career_lens_csrf", path="/")
        elif csrf_failure == "invalid":
            client.headers["X-CSRF-Token"] = "invalid-synthetic-token"
        else:
            client.headers["Origin"] = "https://untrusted.example.test"
        response = client.delete(f"/api/v1/analyses/{uuid4()}")

    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed."}
    assert response.headers["cache-control"] == "no-store"
    deletion.assert_not_called()


def test_delete_requires_authentication(synthetic_csrf_environment,
                                       synthetic_rate_limit_settings,
                                       monkeypatch):
    from app.security import rate_limit_dependencies

    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )
    with TestClient(app) as client:
        response = client.delete(f"/api/v1/analyses/{uuid4()}")
    assert response.status_code == 401
    assert response.headers["cache-control"] == "no-store"


def test_invalid_analysis_uuid_returns_422_with_valid_auth_and_csrf(
    monkeypatch, authenticated_workspace
):
    deletion = Mock(return_value=True)
    monkeypatch.setattr(analyses_api, "delete_saved_analysis", deletion)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.delete("/api/v1/analyses/not-a-uuid")
    assert response.status_code == 422
    deletion.assert_not_called()


def test_missing_non_owned_and_repeated_deletions_share_the_same_404(
    monkeypatch, authenticated_workspace
):
    deletion = Mock(return_value=False)
    monkeypatch.setattr(analyses_api, "delete_saved_analysis", deletion)
    with TestClient(app) as client:
        configure_workspace_client(client)
        responses = [
            client.delete(f"/api/v1/analyses/{uuid4()}")
            for _ in range(3)
        ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    assert all(
        response.json() == {"detail": "Saved analysis not found."}
        for response in responses
    )
    assert all(response.headers["cache-control"] == "no-store" for response in responses)
    assert deletion.call_count == 3


def test_database_failure_returns_sanitized_503_and_no_store(
    monkeypatch, authenticated_workspace
):
    deletion = Mock(side_effect=AnalysisDeletionUnavailable("private transaction data"))
    monkeypatch.setattr(analyses_api, "delete_saved_analysis", deletion)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.delete(f"/api/v1/analyses/{uuid4()}")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Analysis deletion is temporarily unavailable."
    }
    assert "private transaction data" not in response.text
    assert response.headers["cache-control"] == "no-store"
