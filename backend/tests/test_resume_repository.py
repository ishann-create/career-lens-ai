from uuid import uuid4
from unittest.mock import Mock

import pytest
from app.models import Resume
from app.repositories.analysis_types import ResumeMetadataInput
from app.repositories.resumes import (
    create_resume_metadata,
    get_resume_for_owner,
    resume_is_owned_by_user,
)


def test_create_resume_metadata_stores_only_safe_metadata_and_flushes():
    session = Mock()
    owner_id = uuid4()
    metadata = ResumeMetadataInput(
        file_type="pdf", file_size_bytes=1024, page_count=2, word_count=100
    )

    resume = create_resume_metadata(session, owner_id=owner_id, metadata=metadata)

    assert isinstance(resume, Resume)
    assert resume.user_id == owner_id
    assert resume.original_filename == "Resume upload"
    assert (resume.file_type, resume.file_size_bytes) == ("pdf", 1024)
    assert (resume.page_count, resume.word_count) == (2, 100)
    session.add.assert_called_once_with(resume)
    session.flush.assert_called_once_with()
    session.commit.assert_not_called()


@pytest.mark.parametrize("operation", [get_resume_for_owner, resume_is_owned_by_user])
def test_resume_reads_are_scoped_by_resume_and_owner(operation):
    session = Mock()
    resume_id, owner_id = uuid4(), uuid4()
    operation(session, resume_id=resume_id, owner_id=owner_id)
    statement = session.scalar.call_args.args[0]
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "resumes.id =" in compiled
    assert "resumes.user_id =" in compiled


def test_resume_create_propagates_flush_failure_without_commit():
    session = Mock()
    session.flush.side_effect = RuntimeError("database unavailable")
    metadata = ResumeMetadataInput(file_type="docx", file_size_bytes=10, word_count=0)

    with pytest.raises(RuntimeError, match="database unavailable"):
        create_resume_metadata(session, owner_id=uuid4(), metadata=metadata)
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    "values",
    [
        {"file_type": "txt", "file_size_bytes": 10, "word_count": 1},
        {"file_type": "pdf", "file_size_bytes": 0, "word_count": 1},
        {"file_type": "pdf", "file_size_bytes": 10, "word_count": -1},
        {"file_type": "pdf", "file_size_bytes": 10, "word_count": 1, "resume_text": "secret"},
    ],
)
def test_resume_metadata_rejects_invalid_or_unnecessary_fields(values):
    with pytest.raises(ValueError):
        ResumeMetadataInput.model_validate(values)
