"""Register application SQLAlchemy models for Alembic and metadata inspection.

Importing these models configures Python metadata only; it never connects to
PostgreSQL or creates tables.
"""

from app.db.base import Base
from app.models.entities import (
    Analysis,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    Recommendation,
    Resume,
    SkillReview,
    User,
    UserSession,
)


# This is an alias to the one shared metadata collection, not a new MetaData.
metadata = Base.metadata

__all__ = [
    "Analysis",
    "InterviewAnswer",
    "InterviewQuestion",
    "InterviewSession",
    "Recommendation",
    "Resume",
    "SkillReview",
    "User",
    "UserSession",
    "metadata",
]
