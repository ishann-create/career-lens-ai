"""Opt-in PostgreSQL coverage for the analysis repository layer."""

import os

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Analysis, Resume
from app.repositories.analyses import (
    count_analyses_for_owner,
    create_analysis,
    delete_analysis_for_owner,
    get_analysis_for_owner,
    list_analyses_for_owner,
)
from app.repositories.analysis_types import ResumeMetadataInput
from app.repositories.resumes import create_resume_metadata


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def test_analysis_repository_persists_json_and_enforces_owner_scope(
    database_session: Session,
    synthetic_user,
    second_synthetic_user,
    synthetic_resume,
    sample_analysis_data,
):
    own = create_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        data=sample_analysis_data,
    )
    other_resume = create_resume_metadata(
        database_session,
        owner_id=second_synthetic_user.id,
        metadata=ResumeMetadataInput(
            file_type="docx", file_size_bytes=100, page_count=1, word_count=20
        ),
    )
    foreign = create_analysis(
        database_session,
        owner_id=second_synthetic_user.id,
        resume_id=other_resume.id,
        data=sample_analysis_data,
    )
    database_session.flush()
    database_session.expire_all()

    loaded = get_analysis_for_owner(
        database_session, analysis_id=own.id, owner_id=synthetic_user.id
    )
    assert loaded is not None
    assert loaded.skill_snapshot["missing_required_skills"] == ["PostgreSQL"]
    assert get_analysis_for_owner(
        database_session, analysis_id=foreign.id, owner_id=synthetic_user.id
    ) is None
    assert count_analyses_for_owner(database_session, owner_id=synthetic_user.id) == 1
    assert [item.id for item in list_analyses_for_owner(
        database_session, owner_id=synthetic_user.id
    )] == [own.id]


def test_analysis_repository_delete_leaves_resume_and_removes_analysis(
    database_session: Session,
    synthetic_user,
    synthetic_resume,
    sample_analysis_data,
):
    analysis = create_analysis(
        database_session,
        owner_id=synthetic_user.id,
        resume_id=synthetic_resume.id,
        data=sample_analysis_data,
    )
    database_session.flush()

    assert delete_analysis_for_owner(
        database_session, analysis_id=analysis.id, owner_id=synthetic_user.id
    ) is True
    database_session.flush()
    assert database_session.scalar(
        select(Analysis.id).where(Analysis.id == analysis.id)
    ) is None
    assert database_session.scalar(
        select(Resume.id).where(Resume.id == synthetic_resume.id)
    ) == synthetic_resume.id
