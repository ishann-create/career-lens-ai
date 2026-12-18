"""Opt-in PostgreSQL coverage for atomic analysis persistence."""

import os

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from app.models import Analysis, Resume
from app.repositories.analyses import list_analyses_for_owner
from app.repositories.analysis_types import ResumeMetadataInput
from app.services.analysis_persistence_service import (
    AnalysisIntegrityFailure,
    persist_analysis,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def test_postgres_persistence_round_trips_owned_json_and_timestamps(
    database_session: Session,
    synthetic_user,
    second_synthetic_user,
    synthetic_match_report,
):
    saved = persist_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_metadata=ResumeMetadataInput(
            file_type="pdf", file_size_bytes=2048, page_count=2, word_count=240
        ),
        match_report=synthetic_match_report,
    )
    other_saved = persist_analysis(
        database_session,
        owner_id=second_synthetic_user.id,
        resume_metadata=ResumeMetadataInput(
            file_type="docx", file_size_bytes=1536, page_count=1, word_count=120
        ),
        match_report=synthetic_match_report,
    )
    database_session.expire_all()

    analysis = database_session.scalar(
        select(Analysis).where(
            Analysis.id == saved.analysis_id,
            Analysis.user_id == synthetic_user.id,
        )
    )
    resume = database_session.scalar(
        select(Resume).where(
            Resume.id == saved.resume_id,
            Resume.user_id == synthetic_user.id,
        )
    )
    assert analysis is not None
    assert resume is not None
    assert analysis.resume_id == resume.id
    assert analysis.skill_snapshot["missing_required_skills"] == ["PostgreSQL"]
    assert analysis.scoring_version == synthetic_match_report.scoring_version
    assert analysis.snapshot_version == 1
    assert analysis.created_at.tzinfo is not None
    assert analysis.created_at.utcoffset() is not None
    assert resume.original_filename == "Resume upload"
    assert [row.id for row in list_analyses_for_owner(
        database_session, owner_id=synthetic_user.id
    )] == [saved.analysis_id]
    assert [row.id for row in list_analyses_for_owner(
        database_session, owner_id=second_synthetic_user.id
    )] == [other_saved.analysis_id]


def test_analysis_insert_failure_rolls_back_previously_flushed_resume(
    database_session: Session,
    synthetic_user,
    synthetic_match_report,
):
    baseline = database_session.scalar(
        select(func.count()).select_from(Resume).where(Resume.user_id == synthetic_user.id)
    )

    def violate_analysis_check(session, flush_context, instances):
        for pending in session.new:
            if isinstance(pending, Analysis):
                pending.score_status = "invalid-test-status"

    event.listen(database_session, "before_flush", violate_analysis_check)
    try:
        with pytest.raises(AnalysisIntegrityFailure, match="could not be saved"):
            persist_analysis(
                database_session,
                owner_id=synthetic_user.id,
                resume_metadata=ResumeMetadataInput(
                    file_type="docx", file_size_bytes=512, page_count=1, word_count=50
                ),
                match_report=synthetic_match_report,
            )
    finally:
        event.remove(database_session, "before_flush", violate_analysis_check)
    remaining = database_session.scalar(
        select(func.count()).select_from(Resume).where(Resume.user_id == synthetic_user.id)
    )
    assert remaining == baseline
