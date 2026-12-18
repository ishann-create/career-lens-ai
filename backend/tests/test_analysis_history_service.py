"""Pagination and safe response mapping for analysis history."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import Mock

import pytest

from app.services import analysis_history_service


def test_history_service_maps_only_safe_summary_fields(monkeypatch):
    owner_id, analysis_id = uuid4(), uuid4()
    created_at = datetime.now(UTC)
    row = SimpleNamespace(
        id=analysis_id,
        target_job_title="Synthetic role",
        overall_score=None,
        required_skill_coverage=75.0,
        preferred_skill_coverage=None,
        created_at=created_at,
        # These internal fields intentionally do not appear in the public DTO.
        user_id=owner_id,
        resume_id=uuid4(),
        score_status="partial",
        scoring_version="v1",
    )
    listed = Mock(return_value=[row])
    counted = Mock(return_value=11)
    monkeypatch.setattr(analysis_history_service, "list_analysis_page_for_owner", listed)
    monkeypatch.setattr(analysis_history_service, "count_analyses_for_owner", counted)

    session = Mock()
    page = analysis_history_service.get_analysis_history(
        session, owner_id=owner_id, page=2, page_size=10
    )

    assert page.model_dump(mode="json") == {
        "items": [{
            "id": str(analysis_id),
            "job_title": "Synthetic role",
            "overall_match_score": None,
            "required_skill_coverage": 75.0,
            "preferred_skill_coverage": None,
            "created_at": created_at.isoformat().replace("+00:00", "Z"),
        }],
        "page": 2,
        "page_size": 10,
        "total_items": 11,
        "total_pages": 2,
        "has_next": False,
        "has_previous": True,
    }
    listed.assert_called_once_with(
        session, owner_id=owner_id, page=2, page_size=10
    )
    counted.assert_called_once_with(session, owner_id=owner_id)
    assert "user_id" not in page.items[0].model_dump()
    assert "resume_id" not in page.items[0].model_dump()


def test_history_service_empty_and_out_of_range_pages(monkeypatch):
    list_page = Mock(return_value=[])
    count = Mock(return_value=0)
    monkeypatch.setattr(analysis_history_service, "list_analysis_page_for_owner", list_page)
    monkeypatch.setattr(analysis_history_service, "count_analyses_for_owner", count)

    empty = analysis_history_service.get_analysis_history(
        Mock(), owner_id=uuid4(), page=1, page_size=10
    )
    out_of_range = analysis_history_service.get_analysis_history(
        Mock(), owner_id=uuid4(), page=50, page_size=10
    )

    assert empty.items == [] and empty.total_pages == 0
    assert empty.has_previous is False and empty.has_next is False
    assert out_of_range.items == [] and out_of_range.total_items == 0
    assert out_of_range.has_previous is True and out_of_range.has_next is False
    list_page.assert_not_called()
    assert count.call_count == 2


@pytest.mark.parametrize("page,page_size", [(0, 10), (1, 0), (1, 51)])
def test_history_service_rejects_invalid_pagination(page, page_size):
    with pytest.raises(ValueError):
        analysis_history_service.get_analysis_history(
            Mock(), owner_id=uuid4(), page=page, page_size=page_size
        )
