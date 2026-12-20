"""Shared test fixtures for isolated process-local rate-limit state."""

import pytest
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core import csrf_config
from app.core.auth_config import AuthSettings
from app.core.csrf_config import CsrfSettings
from app.main import app
from app.models import User, UserSession
from app.core.rate_limit_config import RateLimitSettings
from app.security.rate_limit_dependencies import get_rate_limiter
from app.security.rate_limiter import InMemoryRateLimiter
from app.security.csrf import generate_csrf_token
from app.security.dependencies import get_authenticated_db
from app.security.csrf_dependencies import get_csrf_database
from app.security.tokens import generate_session_token, hash_session_token
from workspace_auth import reset_workspace_credentials, set_workspace_credentials


_NO_OVERRIDE = object()


@pytest.fixture
def synthetic_rate_limit_settings():
    """Provide deterministic policies without reading real dotenv values."""
    return RateLimitSettings(
        hash_key=b"T" * 32,
        max_identities=10_000,
        login_ip_max=10,
        login_ip_window=60,
        login_account_max=5,
        login_account_window=300,
        registration_ip_max=3,
        registration_ip_window=600,
        csrf_ip_max=60,
        csrf_ip_window=60,
        resume_ip_max=10,
        resume_ip_window=60,
        read_ip_max=60,
        read_ip_window=60,
        recommendation_ip_max=5,
        recommendation_ip_window=60,
        interview_ip_max=5,
        interview_ip_window=60,
    )


@pytest.fixture
def synthetic_csrf_environment(monkeypatch):
    """Use test-only CSRF and cookie settings without reading real .env files."""
    csrf_settings = CsrfSettings(
        secret_key=b"C" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({"http://localhost:5173"}),
    )
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: csrf_settings)
    monkeypatch.setattr("app.security.csrf.get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr("app.security.cookies.get_auth_settings", lambda: auth_settings)
    return csrf_settings


@pytest.fixture
def authenticated_workspace(monkeypatch, synthetic_rate_limit_settings):
    """Give business-logic API tests one synthetic signed-in user.

    Access-control tests deliberately do not request this fixture and exercise
    the real session and CSRF dependencies instead.
    """
    from app.security import cookies, rate_limit_dependencies

    user = User(
        full_name="Synthetic Workspace User",
        email_normalized="workspace-test@example.com",
        password_hash="synthetic-test-hash",
        is_active=True,
    )
    user.id = uuid4()
    user.created_at = datetime.now(UTC)
    auth_settings = AuthSettings(_env_file=None, app_env="testing")
    csrf_settings = CsrfSettings(
        secret_key=b"W" * 32,
        cookie_name="career_lens_csrf",
        header_name="X-CSRF-Token",
        token_ttl_seconds=900,
        trusted_origins=frozenset({"http://localhost:5173"}),
    )
    monkeypatch.setattr(csrf_config, "get_csrf_settings", lambda: csrf_settings)
    monkeypatch.setattr(cookies, "get_auth_settings", lambda: auth_settings)
    monkeypatch.setattr(
        "app.security.csrf.get_auth_settings", lambda: auth_settings
    )
    token = generate_session_token(settings=auth_settings)
    session_record = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        created_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(hours=1),
    )
    session_record.user = user

    class WorkspaceSession:
        def __init__(self):
            self.scalar_calls = 0
            self.rollback_calls = 0

        def scalar(self, statement):
            self.scalar_calls += 1
            digest = next(
                value for value in statement.compile().params.values()
                if isinstance(value, bytes)
            )
            return session_record if digest == session_record.token_hash else None

        def rollback(self):
            self.rollback_calls += 1

    session = WorkspaceSession()
    # The test fixture keeps the authenticated ORM user as its public value;
    # expose its test double for focused assertions about database behavior.
    user._test_workspace_session = session
    csrf_token = generate_csrf_token(session_token=token, settings=csrf_settings)
    credentials_token = set_workspace_credentials({
        "cookies": {
            auth_settings.session_cookie_name: token,
            csrf_settings.cookie_name: csrf_token,
        },
        "cookie_path": auth_settings.cookie_path,
        "headers": {
            "Origin": "http://localhost:5173",
            csrf_settings.header_name: csrf_token,
        },
    })
    monkeypatch.setattr(
        rate_limit_dependencies,
        "get_rate_limit_settings",
        lambda: synthetic_rate_limit_settings,
    )

    targets = (get_authenticated_db, get_csrf_database)
    previous = {target: app.dependency_overrides.get(target) for target in targets}

    def override_db():
        yield session

    app.dependency_overrides[get_authenticated_db] = override_db
    app.dependency_overrides[get_csrf_database] = override_db
    try:
        yield user
    finally:
        for target, override in previous.items():
            if override is None:
                app.dependency_overrides.pop(target, None)
            else:
                app.dependency_overrides[target] = override
        reset_workspace_credentials(credentials_token)


@pytest.fixture(autouse=True)
def isolated_rate_limit_store():
    """Give each test its own store so API limits cannot leak across tests."""
    previous = app.dependency_overrides.get(get_rate_limiter, _NO_OVERRIDE)
    limiter = InMemoryRateLimiter()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    try:
        yield limiter
    finally:
        if previous is _NO_OVERRIDE:
            app.dependency_overrides.pop(get_rate_limiter, None)
        else:
            app.dependency_overrides[get_rate_limiter] = previous


@pytest.fixture
def sample_analysis_data():
    """Build validated, synthetic analysis input for repository tests."""
    from app.repositories.analysis_types import (
        AnalysisCreateData,
        AnalysisMetadata,
        AnalysisScoreDetails,
        AnalysisSkillSnapshot,
    )
    return AnalysisCreateData.model_validate(
        {
            "target_job_title": "Synthetic Engineer Role",
            "overall_score": 82.5,
            "score_status": "partial",
            "required_skill_coverage": 80.0,
            "preferred_skill_coverage": None,
            "semantic_similarity": None,
            "semantic_component": None,
            "scoring_version": "v1",
            "snapshot_version": 1,
            "skill_snapshot": AnalysisSkillSnapshot.model_validate(
                {
                    "candidate_skills": ["Python"],
                    "required_skills": ["Python", "PostgreSQL"],
                    "preferred_skills": [],
                    "unclassified_skills": [],
                    "matched_required_skills": ["Python"],
                    "missing_required_skills": ["PostgreSQL"],
                    "matched_preferred_skills": [],
                    "missing_preferred_skills": [],
                    "matched_unclassified_skills": [],
                    "missing_unclassified_skills": [],
                    "additional_candidate_skills": [],
                    "total_matched_unique_skills": 1,
                    "skill_gap_analysis": {
                        "summary": {
                            "total_required_skills": 2,
                            "matched_required_count": 1,
                            "missing_required_count": 1,
                            "total_preferred_skills": 0,
                            "matched_preferred_count": 0,
                            "missing_preferred_count": 0,
                            "unclassified_gap_count": 0,
                            "total_unique_missing_skills": 1,
                            "relevant_strengths_count": 1,
                            "additional_skills_count": 0,
                        },
                        "high_priority": [],
                        "medium_priority": [],
                        "review_priority": [],
                        "relevant_strengths": ["Python"],
                        "additional_skills": [],
                        "category_analysis": {},
                        "suggested_learning_order": ["PostgreSQL"],
                        "limitations": [],
                    },
                }
            ),
            "score_details": AnalysisScoreDetails(
                effective_weights={"required": 0.7, "preferred": 0.3},
                weighted_contributions={"required": 56.0},
            ),
            "analysis_metadata": AnalysisMetadata(
                experience={
                    "required_min_years": None,
                    "required_max_years": None,
                    "evaluated": False,
                },
                embedding={
                    "model_name": "synthetic-model",
                    "dimension": None,
                    "resume_chunks": None,
                    "job_chunks": None,
                    "available": False,
                },
                warnings=["Synthetic warning."],
                disclaimer="Synthetic estimated alignment.",
            ),
        }
    )


@pytest.fixture
def synthetic_match_report(sample_analysis_data):
    """Return synthetic MatchResponse data for persistence tests."""
    from app.schemas.match import EmbeddingMetadata, ExperienceMatch, MatchResponse

    data = sample_analysis_data
    skills = data.skill_snapshot
    return MatchResponse(
        filename="Synthetic Candidate Name.pdf",
        job_title=data.target_job_title,
        overall_score=data.overall_score,
        score_status=data.score_status,
        scoring_version=data.scoring_version,
        candidate_skills=skills.candidate_skills,
        required_skills=skills.required_skills,
        preferred_skills=skills.preferred_skills,
        unclassified_skills=skills.unclassified_skills,
        matched_required_skills=skills.matched_required_skills,
        missing_required_skills=skills.missing_required_skills,
        matched_preferred_skills=skills.matched_preferred_skills,
        missing_preferred_skills=skills.missing_preferred_skills,
        matched_unclassified_skills=skills.matched_unclassified_skills,
        missing_unclassified_skills=skills.missing_unclassified_skills,
        additional_candidate_skills=skills.additional_candidate_skills,
        total_matched_unique_skills=skills.total_matched_unique_skills,
        required_skill_coverage=data.required_skill_coverage,
        preferred_skill_coverage=data.preferred_skill_coverage,
        semantic_similarity=data.semantic_similarity,
        semantic_component=data.semantic_component,
        effective_weights=data.score_details.effective_weights,
        weighted_contributions=data.score_details.weighted_contributions,
        experience=ExperienceMatch(
            required_min_years=None, required_max_years=None, evaluated=False
        ),
        embedding=EmbeddingMetadata(
            model_name="synthetic-model",
            dimension=None,
            resume_chunks=None,
            job_chunks=None,
            available=False,
        ),
        warnings=list(data.analysis_metadata.warnings),
        disclaimer=data.analysis_metadata.disclaimer,
        skill_gap_analysis=skills.skill_gap_analysis,
    )
