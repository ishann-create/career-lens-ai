"""Transaction behavior for owner-scoped saved-analysis deletion."""

from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.exc import OperationalError

from app.services import analysis_deletion_service
from app.services.analysis_deletion_service import AnalysisDeletionUnavailable


def test_delete_commits_only_after_owner_scoped_repository_delete(monkeypatch):
    session = Mock()
    analysis_id, owner_id = uuid4(), uuid4()
    repository = Mock(return_value=True)
    monkeypatch.setattr(
        analysis_deletion_service, "delete_analysis_for_owner", repository
    )

    assert analysis_deletion_service.delete_saved_analysis(
        session, analysis_id=analysis_id, owner_id=owner_id
    ) is True

    repository.assert_called_once_with(
        session, analysis_id=analysis_id, owner_id=owner_id
    )
    session.commit.assert_called_once_with()
    session.rollback.assert_not_called()


def test_missing_or_non_owned_analysis_does_not_commit(monkeypatch):
    session = Mock()
    monkeypatch.setattr(
        analysis_deletion_service,
        "delete_analysis_for_owner",
        Mock(return_value=False),
    )

    assert analysis_deletion_service.delete_saved_analysis(
        session, analysis_id=uuid4(), owner_id=uuid4()
    ) is False
    session.commit.assert_not_called()
    session.rollback.assert_not_called()


@pytest.mark.parametrize("failure_stage", ["delete", "commit"])
def test_database_failure_rolls_back_and_raises_sanitized_error(
    monkeypatch, failure_stage
):
    session = Mock()
    repository = Mock(return_value=True)
    monkeypatch.setattr(
        analysis_deletion_service, "delete_analysis_for_owner", repository
    )
    if failure_stage == "delete":
        repository.side_effect = OperationalError(
            "private SQL", {}, Exception("private cause")
        )
    else:
        session.commit.side_effect = OperationalError(
            "private SQL", {}, Exception("private cause")
        )

    with pytest.raises(AnalysisDeletionUnavailable) as error:
        analysis_deletion_service.delete_saved_analysis(
            session, analysis_id=uuid4(), owner_id=uuid4()
        )

    assert "private SQL" not in str(error.value)
    assert "private cause" not in str(error.value)
    session.rollback.assert_called_once_with()
