"""Optional-save behavior for the authenticated matching endpoint."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.analysis_persistence_service import (
    AnalysisDatabaseUnavailable,
    PersistedAnalysis,
)
from app.services.resume_processor import ProcessedResume
from workspace_auth import configure_workspace_client


def _match_engine_result(report):
    values = report.model_dump(mode="python")
    values.update(
        required_min_years=2.0,
        required_max_years=4.0,
        model_name=report.embedding.model_name,
        dimension=report.embedding.dimension,
        resume_chunks=report.embedding.resume_chunks,
        job_chunks=report.embedding.job_chunks,
        embedding_available=report.embedding.available,
    )
    return SimpleNamespace(**values)


def _submit(client, form_data):
    return client.post(
        "/api/v1/matches/analyze",
        files={
            "file": (
                "Private Candidate Name.pdf",
                b"synthetic PDF bytes",
                "application/pdf",
            )
        },
        data={
            "job_description": "Synthetic job description with sufficient length.",
            **form_data,
        },
    )


def _mock_matching(monkeypatch, report):
    from app.api import matches

    processed = ProcessedResume(
        filename="Private Candidate Name.pdf",
        page_count=1,
        extracted_text="Synthetic candidate resume text",
        cleaned_text="Synthetic candidate resume text",
        file_type="pdf",
        file_size_bytes=19,
    )
    parser = Mock(return_value=processed)

    async def parse_upload(_file):
        return parser()

    matcher = Mock(return_value=_match_engine_result(report))
    monkeypatch.setattr(matches, "process_resume_upload", parse_upload)
    monkeypatch.setattr(matches, "analyze_resume_job_match", matcher)
    monkeypatch.setattr(
        matches, "analyze_skill_gaps", lambda _result: report.skill_gap_analysis
    )
    return parser, matcher


@pytest.mark.parametrize("form_data", [{}, {"save_analysis": "false"}])
def test_matching_without_save_preserves_response_and_does_not_persist(
    monkeypatch, authenticated_workspace, synthetic_match_report, form_data
):
    from app.api import matches

    parser, matcher = _mock_matching(monkeypatch, synthetic_match_report)
    persistence = Mock()
    monkeypatch.setattr(matches, "persist_analysis", persistence)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = _submit(client, form_data)

    assert response.status_code == 200
    payload = response.json()
    expected_keys = set(synthetic_match_report.model_dump(mode="json"))
    assert set(payload) == expected_keys
    assert "saved_analysis" not in payload
    assert parser.call_count == matcher.call_count == 1
    persistence.assert_not_called()


def test_matching_save_persists_once_for_authenticated_user_and_returns_metadata(
    monkeypatch, authenticated_workspace, synthetic_match_report
):
    from app.api import matches

    parser, matcher = _mock_matching(monkeypatch, synthetic_match_report)
    saved_id = uuid4()
    created_at = datetime.now(UTC)
    persistence = Mock(
        return_value=PersistedAnalysis(
            analysis_id=saved_id,
            resume_id=uuid4(),
            owner_id=authenticated_workspace.id,
            target_job_title=synthetic_match_report.job_title,
            overall_score=synthetic_match_report.overall_score,
            score_status=synthetic_match_report.score_status,
            scoring_version=synthetic_match_report.scoring_version,
            snapshot_version=1,
            created_at=created_at,
        )
    )
    monkeypatch.setattr(matches, "persist_analysis", persistence)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = _submit(client, {"save_analysis": "true"})

    assert response.status_code == 200
    assert response.json()["saved_analysis"]["id"] == str(saved_id)
    returned_created = datetime.fromisoformat(
        response.json()["saved_analysis"]["created_at"].replace("Z", "+00:00")
    )
    assert returned_created == created_at
    assert parser.call_count == matcher.call_count == 1
    persistence.assert_called_once()
    assert persistence.call_args.args[0] is not None
    assert persistence.call_args.kwargs["owner_id"] == authenticated_workspace.id
    assert persistence.call_args.kwargs["resume_metadata"].file_size_bytes == 19
    assert persistence.call_args.kwargs["resume_metadata"].file_type == "pdf"
    assert persistence.call_args.kwargs["resume_metadata"].word_count == 4
    assert persistence.call_args.kwargs["match_report"].overall_score == (
        synthetic_match_report.overall_score
    )
    assert "Synthetic candidate resume text" not in response.text


@pytest.mark.parametrize("csrf_case", ["missing", "invalid"])
def test_save_request_still_requires_valid_csrf(
    csrf_case,
    monkeypatch,
    authenticated_workspace,
    synthetic_match_report,
):
    from app.api import matches

    parser, matcher = _mock_matching(monkeypatch, synthetic_match_report)
    persistence = Mock()
    monkeypatch.setattr(matches, "persist_analysis", persistence)

    with TestClient(app) as client:
        configure_workspace_client(client)
        if csrf_case == "missing":
            client.cookies.delete("career_lens_csrf", path="/")
        else:
            client.headers["X-CSRF-Token"] = "invalid-token"
        response = _submit(client, {"save_analysis": "true"})

    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed."}
    assert parser.call_count == matcher.call_count == 0
    persistence.assert_not_called()


def test_save_request_still_requires_authentication(
    monkeypatch,
    synthetic_csrf_environment,
    synthetic_rate_limit_settings,
):
    from app.api import matches

    monkeypatch.setattr(
        "app.security.rate_limit_dependencies.get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )
    matcher = Mock(side_effect=AssertionError("anonymous request reached matching"))
    persistence = Mock(side_effect=AssertionError("anonymous request reached persistence"))
    monkeypatch.setattr(matches, "analyze_resume_job_match", matcher)
    monkeypatch.setattr(matches, "persist_analysis", persistence)

    with TestClient(app) as client:
        response = _submit(client, {"save_analysis": "true"})

    assert response.status_code == 401
    assert matcher.call_count == persistence.call_count == 0


def test_invalid_save_boolean_returns_422_before_analysis(
    monkeypatch, authenticated_workspace, synthetic_match_report
):
    from app.api import matches

    parser, matcher = _mock_matching(monkeypatch, synthetic_match_report)
    persistence = Mock()
    monkeypatch.setattr(matches, "persist_analysis", persistence)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = _submit(client, {"save_analysis": "sometimes"})

    assert response.status_code == 422
    assert parser.call_count == matcher.call_count == 0
    persistence.assert_not_called()


def test_persistence_failure_returns_sanitized_503_and_does_not_claim_saved(
    monkeypatch, authenticated_workspace, synthetic_match_report
):
    from app.api import matches

    parser, matcher = _mock_matching(monkeypatch, synthetic_match_report)
    monkeypatch.setattr(
        matches,
        "persist_analysis",
        Mock(side_effect=AnalysisDatabaseUnavailable("private connection details")),
    )

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = _submit(client, {"save_analysis": "true"})

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Analysis persistence is temporarily unavailable."
    }
    assert "private connection details" not in response.text
    assert parser.call_count == matcher.call_count == 1
