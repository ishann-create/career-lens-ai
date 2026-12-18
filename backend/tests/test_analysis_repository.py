from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import Mock

import pytest

from app.models import Analysis
from app.repositories.analyses import (
    count_analyses_for_owner,
    create_analysis,
    delete_analysis_for_owner,
    get_analysis_for_owner,
    list_analyses_for_owner,
    list_analysis_page_for_owner,
)


def test_create_analysis_flushes_validated_snapshot_without_committing(sample_analysis_data):
    session = Mock()
    owner_id, resume_id = uuid4(), uuid4()
    data = sample_analysis_data

    analysis = create_analysis(
        session, owner_id=owner_id, resume_id=resume_id, data=data
    )

    assert isinstance(analysis, Analysis)
    assert (analysis.user_id, analysis.resume_id) == (owner_id, resume_id)
    assert analysis.overall_score == data.overall_score
    assert analysis.skill_snapshot["missing_required_skills"] == ["PostgreSQL"]
    assert "resume_text" not in analysis.analysis_metadata
    session.flush.assert_called_once_with()
    session.commit.assert_not_called()


def test_create_analysis_rejects_unvalidated_dictionary(sample_analysis_data):
    with pytest.raises(TypeError, match="AnalysisCreateData"):
        create_analysis(
            Mock(), owner_id=uuid4(), resume_id=uuid4(), data=sample_analysis_data.model_dump()
        )


def test_analysis_detail_query_requires_owner_and_identifier():
    session = Mock()
    get_analysis_for_owner(session, analysis_id=uuid4(), owner_id=uuid4())
    compiled = str(session.scalar.call_args.args[0].compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.id =" in compiled
    assert "analyses.user_id =" in compiled


def test_history_query_selects_compact_rows_and_owner_scope():
    session = Mock()
    session.execute.return_value.all.return_value = []
    list_analyses_for_owner(session, owner_id=uuid4())
    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.user_id =" in sql
    assert "ORDER BY analyses.created_at DESC, analyses.id DESC" in sql
    assert "skill_snapshot" not in sql


def test_history_maps_selected_fields_to_summary_without_loading_snapshot():
    session = Mock()
    owner_id, analysis_id, resume_id = uuid4(), uuid4(), uuid4()
    created_at = datetime.now(timezone.utc)
    session.execute.return_value.all.return_value = [
        Mock(
            _mapping={
                "id": analysis_id,
                "user_id": owner_id,
                "resume_id": resume_id,
                "target_job_title": "Synthetic role",
                "overall_score": 75.0,
                "required_skill_coverage": 70.0,
                "preferred_skill_coverage": None,
                "score_status": "complete",
                "scoring_version": "v1",
                "created_at": created_at,
            }
        )
    ]

    items = list_analyses_for_owner(session, owner_id=owner_id)

    assert len(items) == 1
    assert items[0].id == analysis_id
    assert items[0].overall_score == 75.0
    assert items[0].required_skill_coverage == 70.0
    assert items[0].preferred_skill_coverage is None
    assert items[0].created_at == created_at


def test_public_page_query_uses_owner_filter_order_and_database_pagination():
    session = Mock()
    session.execute.return_value.all.return_value = []
    owner_id = uuid4()

    list_analysis_page_for_owner(
        session, owner_id=owner_id, page=3, page_size=10
    )

    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.user_id =" in sql
    assert "ORDER BY analyses.created_at DESC, analyses.id DESC" in sql
    assert "LIMIT 10 OFFSET 20" in sql
    assert "analyses.user_id," not in sql
    assert "analyses.resume_id" not in sql
    assert "skill_snapshot" not in sql


@pytest.mark.parametrize(
    "limit,offset",
    [(0, 0), (51, 0), (True, 0), (10, -1), (10, True), (10, 10_001)],
)
def test_history_rejects_invalid_pagination(limit, offset):
    with pytest.raises(ValueError):
        list_analyses_for_owner(Mock(), owner_id=uuid4(), limit=limit, offset=offset)


def test_history_keyset_cursor_is_validated_and_applied():
    session = Mock()
    session.execute.return_value.all.return_value = []
    timestamp = datetime.now(timezone.utc)
    list_analyses_for_owner(
        session, owner_id=uuid4(), before_created_at=timestamp, before_analysis_id=uuid4()
    )
    sql = str(session.execute.call_args.args[0].compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.created_at <" in sql
    assert "analyses.created_at =" in sql
    assert "analyses.id <" in sql


def test_history_rejects_partial_or_naive_cursor():
    with pytest.raises(ValueError, match="Both cursor"):
        list_analyses_for_owner(
            Mock(),
            owner_id=uuid4(),
            before_created_at=datetime.now(timezone.utc),
        )
    with pytest.raises(ValueError, match="timezone-aware"):
        list_analyses_for_owner(
            Mock(), owner_id=uuid4(), before_created_at=datetime.now(), before_analysis_id=uuid4()
        )


def test_count_is_owner_scoped():
    session = Mock()
    session.scalar.return_value = 4
    assert count_analyses_for_owner(session, owner_id=uuid4()) == 4
    sql = str(session.scalar.call_args.args[0].compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.user_id =" in sql


def test_delete_is_owner_scoped_and_does_not_commit():
    session = Mock()
    session.scalar.return_value = None
    assert delete_analysis_for_owner(session, analysis_id=uuid4(), owner_id=uuid4()) is False
    sql = str(session.scalar.call_args.args[0].compile(compile_kwargs={"literal_binds": True}))
    assert "analyses.id =" in sql
    assert "analyses.user_id =" in sql
    session.commit.assert_not_called()
