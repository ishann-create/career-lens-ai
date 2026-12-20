"""Synthetic API coverage for saved AI guidance generation boundaries."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import Mock

from fastapi.testclient import TestClient

from app.api import persistent_guidance as guidance_api
from app.main import app
from app.schemas.interview import InterviewDiagnostics, InterviewQuestion, InterviewResponse
from app.schemas.persistent_guidance import SavedRecommendation
from app.schemas.recommendation import RecommendationsResponse, ResumeImprovement, ProjectIdea
from workspace_auth import configure_workspace_client


def _trusted_detail():
    return SimpleNamespace(
        job_title="Synthetic Frontend Developer",
        overall_score=75.0,
        score_status="partial",
        matched_required_skills=["React", "TypeScript"],
        missing_required_skills=["Docker"],
        matched_preferred_skills=[],
        missing_preferred_skills=["AWS"],
        matched_unclassified_skills=[],
        unclassified_skills=[],
        skill_gap_analysis=SimpleNamespace(model_dump=lambda **_: {
            "high_priority": [], "medium_priority": [],
            "relevant_strengths": ["React"], "suggested_learning_order": ["Docker"],
        }),
        warnings=["Synthetic safe warning."],
    )


def _recommendation(source="rule_based_fallback"):
    return RecommendationsResponse(
        available=source == "ollama",
        source=source,
        model="qwen2.5:1.5b",
        career_assessment="Synthetic guidance based on saved match evidence.",
        resume_improvements=[
            ResumeImprovement(suggestion="Add a relevant example if accurate.", rationale="Evidence helps reviewers."),
            ResumeImprovement(suggestion="Clarify project outcomes.", rationale="Specific outcomes are easier to assess."),
        ],
        learning_roadmap=[],
        project_ideas=[ProjectIdea(title="Portfolio exercise", description="Build a small synthetic project.", skills=["React"])],
        generation_time_seconds=None,
        validation_status="fallback" if source == "rule_based_fallback" else "validated",
    )


def test_saved_recommendation_uses_snapshot_once_and_persists_source(
    monkeypatch, authenticated_workspace
):
    analysis_id = uuid4()
    generation = Mock(return_value=_recommendation())
    saved = SavedRecommendation(
        id=uuid4(), analysis_id=analysis_id, source="rule_based_fallback",
        model="qwen2.5:1.5b", content_version=1, created_at=datetime.now(UTC),
        recommendations=_recommendation(), warnings=["Synthetic safe warning."],
    )
    persistence = Mock(return_value=saved)
    monkeypatch.setattr(guidance_api, "get_saved_analysis_detail", Mock(return_value=_trusted_detail()))
    monkeypatch.setattr(guidance_api, "generate_recommendations", generation)
    monkeypatch.setattr(guidance_api, "save_recommendation", persistence)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.post(f"/api/v1/analyses/{analysis_id}/recommendations")

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["source"] == "rule_based_fallback"
    assert response.json()["recommendations"]["available"] is False
    generation.assert_called_once()
    assert generation.call_args.args[0].overall_score == 75.0
    assert generation.call_args.args[0].missing_required_skills == ["Docker"]
    persistence.assert_called_once()
    assert persistence.call_args.kwargs["owner_id"] == authenticated_workspace.id
    assert persistence.call_args.kwargs["analysis_id"] == analysis_id


def test_saved_interview_persists_one_generated_question_set(
    monkeypatch, authenticated_workspace
):
    analysis_id = uuid4()
    generated = InterviewResponse(
        job_title="Synthetic Frontend Developer", difficulty="intermediate",
        requested_questions=1, total_questions=1, available=False,
        source="rule_based_fallback", model="qwen2.5:1.5b",
        questions=[InterviewQuestion(
            id=1, category="practical", skill="React", skill_status="matched",
            difficulty="intermediate", question="How would you structure a reusable React form?",
            hint="Consider state and validation.", sample_answer=None,
        )],
        generation_time_seconds=None, warnings=[], diagnostics=InterviewDiagnostics(),
    )
    creation = Mock(return_value=SimpleNamespace(
        model_dump=lambda **_: {"id": str(uuid4()), "source": "rule_based_fallback"}
    ))
    # The router returns the declared response type, so model it with a lightweight
    # response-shaped object accepted by FastAPI's response validation.
    from app.schemas.persistent_guidance import PersistentInterviewSession
    session_id = uuid4()
    creation.return_value = PersistentInterviewSession(
        id=session_id, analysis_id=analysis_id, difficulty="intermediate",
        question_count=1, generated_question_count=1, include_answers=False,
        source="rule_based_fallback", model="qwen2.5:1.5b", status="in_progress",
        current_position=1, generation_time_seconds=None, sample_answer_status="not_started",
        warnings=[], created_at=datetime.now(UTC), updated_at=datetime.now(UTC),
        completed_at=None, questions=[],
    )
    generator = Mock(return_value=generated)
    monkeypatch.setattr(guidance_api, "get_saved_analysis_detail", Mock(return_value=_trusted_detail()))
    monkeypatch.setattr(guidance_api, "generate_interview_questions", generator)
    monkeypatch.setattr(guidance_api, "create_interview_session", creation)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.post(
            f"/api/v1/analyses/{analysis_id}/interview-sessions",
            json={"difficulty": "intermediate", "question_count": 1, "include_answers": False},
        )

    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["source"] == "rule_based_fallback"
    assert response.json()["id"] == str(session_id)
    generator.assert_called_once()
    assert generator.call_args.args[0].overall_score == 75.0
    creation.assert_called_once()
    assert creation.call_args.kwargs["owner_id"] == authenticated_workspace.id
    assert creation.call_args.kwargs["include_answers"] is False


def test_saved_guidance_endpoints_require_authentication(synthetic_csrf_environment):
    with TestClient(app) as client:
        response = client.get(f"/api/v1/analyses/{uuid4()}/recommendations")
    assert response.status_code == 401
    assert response.json() == {"detail": "Authentication required."}
    assert response.headers["cache-control"] == "no-store"


def test_saved_recommendation_uuid_route_remains_available(monkeypatch, authenticated_workspace):
    recommendation_id = uuid4()
    saved = SavedRecommendation(
        id=recommendation_id,
        analysis_id=uuid4(),
        source="rule_based_fallback",
        model="qwen2.5:1.5b",
        content_version=1,
        created_at=datetime.now(UTC),
        recommendations=_recommendation(),
        warnings=[],
    )
    lookup = Mock(return_value=saved)
    monkeypatch.setattr(guidance_api, "get_recommendation", lookup)

    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.get(f"/api/v1/recommendations/{recommendation_id}")

    assert response.status_code == 200, response.text
    assert response.json()["id"] == str(recommendation_id)
    lookup.assert_called_once_with(
        authenticated_workspace._test_workspace_session,
        recommendation_id=recommendation_id,
        owner_id=authenticated_workspace.id,
    )


def test_saved_recommendation_generation_rejects_invalid_csrf(
    monkeypatch, authenticated_workspace
):
    generation = Mock(return_value=_recommendation())
    monkeypatch.setattr(guidance_api, "generate_recommendations", generation)
    with TestClient(app) as client:
        configure_workspace_client(client)
        client.headers["X-CSRF-Token"] = "invalid-synthetic-csrf"
        response = client.post(f"/api/v1/analyses/{uuid4()}/recommendations")
    assert response.status_code == 403
    assert response.json() == {"detail": "CSRF validation failed."}
    generation.assert_not_called()


def test_saved_analysis_missing_response_is_sanitized_and_does_not_generate(
    monkeypatch, authenticated_workspace
):
    from app.services.saved_analysis_service import SavedAnalysisNotFound

    loader = Mock(side_effect=SavedAnalysisNotFound("synthetic"))
    generation = Mock(return_value=_recommendation())
    monkeypatch.setattr(guidance_api, "get_saved_analysis_detail", loader)
    monkeypatch.setattr(guidance_api, "generate_recommendations", generation)
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.post(f"/api/v1/analyses/{uuid4()}/recommendations")
    assert response.status_code == 404
    assert response.json() == {"detail": "Saved analysis not found."}
    assert response.headers["cache-control"] == "no-store"
    generation.assert_not_called()


def test_recommendation_persistence_failure_is_sanitized_and_rolled_back(
    monkeypatch, authenticated_workspace
):
    from app.services.persistent_guidance_service import GuidanceUnavailable

    monkeypatch.setattr(guidance_api, "get_saved_analysis_detail", Mock(return_value=_trusted_detail()))
    monkeypatch.setattr(guidance_api, "generate_recommendations", Mock(return_value=_recommendation()))
    monkeypatch.setattr(guidance_api, "save_recommendation", Mock(side_effect=GuidanceUnavailable()))
    with TestClient(app) as client:
        configure_workspace_client(client)
        response = client.post(f"/api/v1/analyses/{uuid4()}/recommendations")
    assert response.status_code == 503
    assert response.json() == {"detail": "Saved preparation is temporarily unavailable."}
    assert "GuidanceUnavailable" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert authenticated_workspace._test_workspace_session.rollback_calls == 2
