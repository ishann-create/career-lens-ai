from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.models import Analysis, Resume
from app.repositories.analysis_types import ResumeMetadataInput
from app.services.analysis_persistence_service import (
    AnalysisDatabaseUnavailable,
    AnalysisIntegrityFailure,
    AnalysisOwnershipError,
    AnalysisPersistenceFailure,
    InvalidAnalysisSnapshotError,
    InvalidPersistenceInput,
    persist_analysis,
)


class FakeSession:
    """Tiny unit-test session that models add, flush, commit and rollback."""

    def __init__(self):
        self.new = set()
        self.dirty = set()
        self.deleted = set()
        self.added = []
        self.commit_count = 0
        self.rollback_count = 0
        self.flush_count = 0
        self.fail_on_flush = None
        self.fail_on_commit = False

    def add(self, instance):
        self.new.add(instance)
        self.added.append(instance)

    def flush(self):
        self.flush_count += 1
        if self.fail_on_flush == self.flush_count:
            raise RuntimeError("synthetic database failure")
        for instance in self.new:
            if getattr(instance, "id", None) is None:
                instance.id = uuid4()
            if hasattr(instance, "created_at") and instance.created_at is None:
                instance.created_at = datetime.now(UTC)
        self.new.clear()

    def commit(self):
        if self.fail_on_commit:
            raise RuntimeError("synthetic commit failure")
        self.commit_count += 1

    def rollback(self):
        self.rollback_count += 1
        self.new.clear()


def _resume_metadata():
    return ResumeMetadataInput(
        file_type="pdf", file_size_bytes=2048, page_count=2, word_count=240
    )


def test_persist_analysis_saves_resume_and_snapshot_for_authenticated_owner(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()

    result = persist_analysis(
        session,
        owner_id=owner_id,
        resume_metadata=_resume_metadata(),
        match_report=synthetic_match_report,
    )

    assert isinstance(result.analysis_id, UUID)
    assert isinstance(result.resume_id, UUID)
    assert result.owner_id == owner_id
    assert result.scoring_version == synthetic_match_report.scoring_version
    assert result.snapshot_version == 1
    assert isinstance(result.created_at, datetime)
    assert session.commit_count == 1
    assert session.rollback_count == 0
    resume = next(row for row in session.added if isinstance(row, Resume))
    analysis = next(row for row in session.added if isinstance(row, Analysis))
    assert len(session.added) == 2
    assert resume.user_id == analysis.user_id == owner_id
    assert resume.id == analysis.resume_id == result.resume_id
    assert resume.original_filename == "Resume upload"
    assert analysis.skill_snapshot["missing_required_skills"] == ["PostgreSQL"]


@pytest.mark.parametrize("owner_id", [None, "not-a-uuid"])
def test_persist_analysis_rejects_untrusted_owner_before_database_writes(
    synthetic_match_report, owner_id
):
    session = FakeSession()
    with pytest.raises(AnalysisOwnershipError):
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )
    assert session.flush_count == 0
    assert session.commit_count == 0


def test_persist_analysis_does_not_commit_unrelated_pending_changes(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()
    session.new.add(object())
    with pytest.raises(InvalidPersistenceInput, match="unrelated pending"):
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )
    assert session.commit_count == 0
    assert session.rollback_count == 0


def test_invalid_snapshot_is_rejected_before_database_writes(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()
    malformed_report = synthetic_match_report.model_copy(
        update={"overall_score": 120}
    )
    with pytest.raises(InvalidAnalysisSnapshotError):
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=malformed_report,
        )
    assert session.flush_count == 0
    assert session.commit_count == 0


def test_resume_insert_failure_rolls_back_without_analysis(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()
    session.fail_on_flush = 1
    with pytest.raises(AnalysisPersistenceFailure):
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )
    assert session.flush_count == 1
    assert not any(isinstance(row, Analysis) for row in session.added)
    assert session.rollback_count == 1
    assert session.commit_count == 0


def test_analysis_insert_failure_rolls_back_resume_insert(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()
    session.fail_on_flush = 2

    with pytest.raises(AnalysisPersistenceFailure, match="could not be saved"):
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )

    assert session.flush_count == 2
    assert session.rollback_count == 1
    assert session.commit_count == 0


def test_commit_failure_rolls_back_and_returns_sanitized_error(
    synthetic_match_report
):
    session = FakeSession()
    owner_id = uuid4()
    session.fail_on_commit = True
    with pytest.raises(AnalysisPersistenceFailure) as raised:
        persist_analysis(
            session,
            owner_id=owner_id,
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )
    assert "synthetic commit failure" not in str(raised.value)
    assert session.rollback_count == 1
    assert session.commit_count == 0


def test_rollback_failure_is_reported_without_driver_details(
    synthetic_match_report
):
    session = FakeSession()
    session.fail_on_flush = 1

    def fail_rollback():
        raise RuntimeError("sensitive driver diagnostics")

    session.rollback = fail_rollback
    with pytest.raises(AnalysisPersistenceFailure) as raised:
        persist_analysis(
            session,
            owner_id=uuid4(),
            resume_metadata=_resume_metadata(),
            match_report=synthetic_match_report,
        )
    assert "sensitive driver diagnostics" not in str(raised.value)


def test_database_exception_categories_are_sanitized(
    synthetic_match_report
):
    from sqlalchemy.exc import DBAPIError, IntegrityError

    for error, expected in (
        (IntegrityError("insert", {}, Exception("sensitive value")), AnalysisIntegrityFailure),
        (DBAPIError("insert", {}, Exception("secret connection")), AnalysisDatabaseUnavailable),
    ):
        session = FakeSession()
        owner_id = uuid4()
        session.fail_on_flush = 1
        # Raise the selected driver-style exception from the first repository flush.
        def fail_flush(error=error):
            raise error

        session.flush = fail_flush
        with pytest.raises(expected) as raised:
            persist_analysis(
                session,
                owner_id=owner_id,
                resume_metadata=_resume_metadata(),
                match_report=synthetic_match_report,
            )
        assert "sensitive value" not in str(raised.value)
        assert "secret connection" not in str(raised.value)
        assert session.rollback_count == 1


def test_no_ai_services_or_engine_are_used_by_persistence_service():
    from app.services import analysis_persistence_service as service

    assert not hasattr(service, "analyze_resume_job_match")
    assert not hasattr(service, "generate_document_embedding")
    assert not hasattr(service, "create_engine")
