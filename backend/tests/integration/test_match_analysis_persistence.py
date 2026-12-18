"""Opt-in end-to-end test for the authenticated save form field."""

import asyncio
import os
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api import matches
from app.main import app
from app.models import Analysis, Resume, User, UserSession
from app.security.csrf import generate_csrf_token
from app.security.tokens import generate_session_token, hash_session_token
from app.services.resume_processor import ProcessedResume


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def _engine_result(match_report):
    values = match_report.model_dump(mode="python")
    values.update(
        required_min_years=2.0,
        required_max_years=4.0,
        model_name=match_report.embedding.model_name,
        dimension=match_report.embedding.dimension,
        resume_chunks=match_report.embedding.resume_chunks,
        job_chunks=match_report.embedding.job_chunks,
        embedding_available=match_report.embedding.available,
    )
    return SimpleNamespace(**values)


def test_authenticated_match_save_persists_with_real_postgres_and_csrf(
    database_session: Session,
    auth_api_integration_context,
    synthetic_user: User,
    synthetic_match_report,
    monkeypatch: pytest.MonkeyPatch,
):
    context = auth_api_integration_context
    session_token = generate_session_token(settings=context.auth_settings)
    database_session.add(
        UserSession(
            user_id=synthetic_user.id,
            token_hash=hash_session_token(session_token),
            created_at=datetime.now(UTC),
            expires_at=datetime.now(UTC) + timedelta(minutes=30),
        )
    )
    database_session.flush()
    csrf_token = generate_csrf_token(
        session_token=session_token,
        settings=context.csrf_settings,
    )

    async def synthetic_processed_resume(_file):
        return ProcessedResume(
            filename="Private Synthetic Name.pdf",
            page_count=1,
            extracted_text="Synthetic resume text only in memory",
            cleaned_text="Synthetic resume text only in memory",
            file_type="pdf",
            file_size_bytes=512,
        )

    monkeypatch.setattr(matches, "process_resume_upload", synthetic_processed_resume)
    monkeypatch.setattr(
        matches,
        "analyze_resume_job_match",
        lambda *_args: _engine_result(synthetic_match_report),
    )
    monkeypatch.setattr(
        matches, "analyze_skill_gaps", lambda _result: synthetic_match_report.skill_gap_analysis
    )

    async def submit():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            client.cookies.set(context.auth_settings.session_cookie_name, session_token)
            client.cookies.set(context.csrf_settings.cookie_name, csrf_token)
            response = await client.post(
                "/api/v1/matches/analyze",
                files={
                    "file": (
                        "Private Synthetic Name.pdf",
                        b"synthetic upload",
                        "application/pdf",
                    )
                },
                data={
                    "job_description": "Synthetic job description with sufficient length.",
                    "save_analysis": "true",
                },
                headers={
                    "Origin": "http://localhost:5173",
                    context.csrf_settings.header_name: csrf_token,
                },
            )
            return response

    response = asyncio.run(submit())
    assert response.status_code == 200
    saved_id = response.json()["saved_analysis"]["id"]
    analysis = database_session.scalar(
        select(Analysis).where(
            Analysis.id == UUID(saved_id), Analysis.user_id == synthetic_user.id
        )
    )
    assert analysis is not None
    resume = database_session.scalar(
        select(Resume).where(
            Resume.id == analysis.resume_id,
            Resume.user_id == synthetic_user.id,
        )
    )
    assert resume is not None
    assert analysis.skill_snapshot["missing_required_skills"] == ["PostgreSQL"]
    assert resume.original_filename == "Resume upload"
    assert resume.file_size_bytes == 512
    assert "Synthetic resume text" not in str(analysis.skill_snapshot)
    assert "Private Synthetic Name" not in str(analysis.analysis_metadata)
