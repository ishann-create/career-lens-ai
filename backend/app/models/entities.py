"""SQLAlchemy models for CareerLens account and analysis data.

The tables intentionally have no fixed ``schema`` on their MetaData. The
application engine maps the default schema to ``DB_SCHEMA`` and Alembic sets
that configured schema as PostgreSQL's search path.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    and_,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PostgreSQLUUID
from sqlalchemy.orm import Mapped, foreign, mapped_column, relationship

from app.db.base import Base


def _uuid_primary_key() -> Mapped[UUID]:
    """Declare a PostgreSQL-generated UUID primary key."""
    return mapped_column(
        PostgreSQLUUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )


class User(Base):
    """Account identity and password verifier; authentication is future work."""

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint(
            "email_normalized",
            name="uq_users_email_normalized",
        ),
        CheckConstraint(
            "email_normalized = lower(email_normalized) "
            "AND email_normalized = btrim(email_normalized) "
            "AND length(email_normalized) > 0",
            name="ck_users_email_normalized",
        ),
        CheckConstraint(
            "length(btrim(full_name)) > 0",
            name="ck_users_full_name",
        ),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email_normalized: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    sessions: Mapped[list[UserSession]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="UserSession.created_at.desc()",
    )
    resumes: Mapped[list[Resume]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Resume.created_at.desc()",
    )
    analyses: Mapped[list[Analysis]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Analysis.created_at.desc()",
    )

    def __repr__(self) -> str:
        """Never include email or password hash in logs or debugging output."""
        return "<User>"


class UserSession(Base):
    """A revocable login session represented only by a token digest."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_user_sessions_token_hash"),
        CheckConstraint(
            "octet_length(token_hash) = 32",
            name="ck_user_sessions_token_hash_length",
        ),
        CheckConstraint(
            "expires_at > created_at",
            name="ck_user_sessions_expiration",
        ),
        CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= created_at",
            name="ck_user_sessions_revocation_time",
        ),
        Index("ix_user_sessions_user_expiry", "user_id", "expires_at"),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_user_sessions_user_id_users", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(back_populates="sessions")

    def __repr__(self) -> str:
        """Avoid exposing token digests when a session is logged or inspected."""
        return "<UserSession>"


class Resume(Base):
    """Minimal upload metadata; uploaded bytes and extracted text are not stored."""

    __tablename__ = "resumes"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_resumes_user_id_id"),
        CheckConstraint(
            "file_type IN ('pdf', 'docx')",
            name="ck_resumes_file_type",
        ),
        CheckConstraint(
            "file_size_bytes BETWEEN 1 AND 5242880",
            name="ck_resumes_file_size",
        ),
        CheckConstraint(
            "page_count IS NULL OR page_count > 0",
            name="ck_resumes_page_count",
        ),
        CheckConstraint("word_count >= 0", name="ck_resumes_word_count"),
        CheckConstraint(
            "length(btrim(original_filename)) > 0",
            name="ck_resumes_filename",
        ),
        Index(
            "ix_resumes_user_created",
            "user_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_resumes_user_id_users", ondelete="CASCADE"),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(String(8), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="resumes")
    analyses: Mapped[list[Analysis]] = relationship(
        primaryjoin=lambda: and_(
            Resume.id == foreign(Analysis.resume_id),
            Resume.user_id == Analysis.user_id,
        ),
        foreign_keys=lambda: [Analysis.resume_id],
        back_populates="resume",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Analysis.created_at.desc()",
    )


class Analysis(Base):
    """Immutable scoring and skill-gap snapshot for one resume and target role."""

    __tablename__ = "analyses"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_analyses_user_id_id"),
        ForeignKeyConstraint(
            ["user_id", "resume_id"],
            ["resumes.user_id", "resumes.id"],
            name="fk_analyses_user_resume",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "score_status IN ('complete', 'partial', "
            "'insufficient_requirements', 'unavailable')",
            name="ck_analyses_score_status",
        ),
        CheckConstraint(
            "overall_score IS NULL OR overall_score BETWEEN 0 AND 100",
            name="ck_analyses_overall_score",
        ),
        CheckConstraint(
            "required_skill_coverage IS NULL OR "
            "required_skill_coverage BETWEEN 0 AND 100",
            name="ck_analyses_required_coverage",
        ),
        CheckConstraint(
            "preferred_skill_coverage IS NULL OR "
            "preferred_skill_coverage BETWEEN 0 AND 100",
            name="ck_analyses_preferred_coverage",
        ),
        CheckConstraint(
            "semantic_similarity IS NULL OR semantic_similarity BETWEEN -1 AND 1",
            name="ck_analyses_semantic_similarity",
        ),
        CheckConstraint(
            "semantic_component IS NULL OR semantic_component BETWEEN 0 AND 100",
            name="ck_analyses_semantic_component",
        ),
        CheckConstraint("snapshot_version > 0", name="ck_analyses_snapshot_version"),
        CheckConstraint(
            "jsonb_typeof(skill_snapshot) = 'object'",
            name="ck_analyses_skill_snapshot_object",
        ),
        CheckConstraint(
            "jsonb_typeof(score_details) = 'object'",
            name="ck_analyses_score_details_object",
        ),
        CheckConstraint(
            "jsonb_typeof(analysis_metadata) = 'object'",
            name="ck_analyses_metadata_object",
        ),
        Index(
            "ix_analyses_user_created",
            "user_id",
            text("created_at DESC"),
        ),
        Index("ix_analyses_user_resume", "user_id", "resume_id"),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey("users.id", name="fk_analyses_user_id_users", ondelete="CASCADE"),
        nullable=False,
    )
    resume_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    target_job_title: Mapped[str | None] = mapped_column(String(200))
    overall_score: Mapped[float | None] = mapped_column(Float)
    score_status: Mapped[str] = mapped_column(String(32), nullable=False)
    required_skill_coverage: Mapped[float | None] = mapped_column(Float)
    preferred_skill_coverage: Mapped[float | None] = mapped_column(Float)
    semantic_similarity: Mapped[float | None] = mapped_column(Float)
    semantic_component: Mapped[float | None] = mapped_column(Float)
    scoring_version: Mapped[str] = mapped_column(
        String(32), nullable=False, default="v1", server_default=text("'v1'")
    )
    snapshot_version: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default=text("1")
    )
    skill_snapshot: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    score_details: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    analysis_metadata: Mapped[dict[str, object]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="analyses")
    resume: Mapped[Resume] = relationship(
        primaryjoin=lambda: and_(
            Resume.id == foreign(Analysis.resume_id),
            Resume.user_id == Analysis.user_id,
        ),
        foreign_keys=lambda: [Analysis.resume_id],
        back_populates="analyses",
    )
    recommendations: Mapped[list[Recommendation]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Recommendation.created_at.desc()",
    )
    interview_sessions: Mapped[list[InterviewSession]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InterviewSession.created_at.desc()",
    )
    skill_reviews: Mapped[list[SkillReview]] = relationship(
        back_populates="analysis",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SkillReview.skill_key",
    )


class Recommendation(Base):
    """One validated recommendation attempt; regenerated attempts are separate rows."""

    __tablename__ = "recommendations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "analysis_id"],
            ["analyses.user_id", "analyses.id"],
            name="fk_recommendations_user_analysis",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "generation_source IN ('ollama', 'groq', 'rule_based_fallback')",
            name="ck_recommendations_source",
        ),
        CheckConstraint(
            "generation_time_seconds IS NULL OR generation_time_seconds >= 0",
            name="ck_recommendations_generation_time",
        ),
        CheckConstraint("content_version > 0", name="ck_recommendations_content_version"),
        CheckConstraint(
            "jsonb_typeof(content) = 'object'",
            name="ck_recommendations_content_object",
        ),
        CheckConstraint(
            "jsonb_typeof(warnings) = 'array'",
            name="ck_recommendations_warnings_array",
        ),
        Index(
            "ix_recommendations_user_analysis_created",
            "user_id",
            "analysis_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    generation_source: Mapped[str] = mapped_column(String(24), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(100))
    content: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    content_version: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=1, server_default=text("1")
    )
    generation_time_seconds: Mapped[float | None] = mapped_column(Float)
    warnings: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    analysis: Mapped[Analysis] = relationship(back_populates="recommendations")


class InterviewSession(Base):
    """Generated question set and resumable practice state for one analysis."""

    __tablename__ = "interview_sessions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "analysis_id"],
            ["analyses.user_id", "analyses.id"],
            name="fk_interview_sessions_user_analysis",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_interview_sessions_difficulty",
        ),
        CheckConstraint(
            "question_count BETWEEN 1 AND 5",
            name="ck_interview_sessions_question_count",
        ),
        CheckConstraint(
            "generated_question_count BETWEEN 0 AND question_count",
            name="ck_interview_sessions_generated_count",
        ),
        CheckConstraint(
            "generation_source IN ('ollama', 'groq', 'rule_based_fallback')",
            name="ck_interview_sessions_source",
        ),
        CheckConstraint(
            "practice_status IN ('in_progress', 'completed', 'abandoned')",
            name="ck_interview_sessions_status",
        ),
        CheckConstraint(
            "sample_answer_status IS NULL OR sample_answer_status IN "
            "('not_requested', 'not_started', 'passed', 'partial')",
            name="ck_interview_sessions_sample_answer_status",
        ),
        CheckConstraint(
            "generation_time_seconds IS NULL OR generation_time_seconds >= 0",
            name="ck_interview_sessions_generation_time",
        ),
        CheckConstraint(
            "(practice_status = 'completed' AND completed_at IS NOT NULL) OR "
            "(practice_status <> 'completed' AND completed_at IS NULL)",
            name="ck_interview_sessions_completed_at",
        ),
        CheckConstraint(
            "completed_at IS NULL OR completed_at >= created_at",
            name="ck_interview_sessions_completion_time",
        ),
        CheckConstraint(
            "jsonb_typeof(warnings) = 'array'",
            name="ck_interview_sessions_warnings_array",
        ),
        Index(
            "ix_interview_sessions_user_analysis_created",
            "user_id",
            "analysis_id",
            text("created_at DESC"),
        ),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    question_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    generated_question_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    include_answers: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    generation_source: Mapped[str] = mapped_column(String(24), nullable=False)
    model_name: Mapped[str | None] = mapped_column(String(100))
    practice_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="in_progress", server_default=text("'in_progress'")
    )
    generation_time_seconds: Mapped[float | None] = mapped_column(Float)
    warnings: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    sample_answer_status: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    analysis: Mapped[Analysis] = relationship(back_populates="interview_sessions")
    questions: Mapped[list[InterviewQuestion]] = relationship(
        back_populates="interview_session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="InterviewQuestion.position",
    )


class InterviewQuestion(Base):
    """One stable, ordered question in an interview session."""

    __tablename__ = "interview_questions"
    __table_args__ = (
        UniqueConstraint(
            "interview_session_id",
            "position",
            name="uq_interview_questions_session_position",
        ),
        CheckConstraint("position BETWEEN 1 AND 5", name="ck_interview_questions_position"),
        CheckConstraint(
            "category IN ('technical', 'practical', 'skill_gap', 'scenario_based', 'behavioral')",
            name="ck_interview_questions_category",
        ),
        CheckConstraint(
            "skill_status IN ('matched', 'missing_required', 'missing_preferred', "
            "'unclassified', 'general')",
            name="ck_interview_questions_skill_status",
        ),
        CheckConstraint(
            "length(btrim(question_text)) BETWEEN 1 AND 300",
            name="ck_interview_questions_text",
        ),
        CheckConstraint(
            "hint IS NULL OR length(hint) <= 180",
            name="ck_interview_questions_hint",
        ),
        CheckConstraint(
            "sample_answer IS NULL OR length(sample_answer) <= 700",
            name="ck_interview_questions_sample_answer",
        ),
        ForeignKeyConstraint(
            ["interview_session_id"],
            ["interview_sessions.id"],
            name="fk_interview_questions_session",
            ondelete="CASCADE",
        ),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    interview_session_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    category: Mapped[str] = mapped_column(String(24), nullable=False)
    skill_name: Mapped[str | None] = mapped_column(Text)
    skill_status: Mapped[str] = mapped_column(String(24), nullable=False)
    question_text: Mapped[str] = mapped_column(String(300), nullable=False)
    hint: Mapped[str | None] = mapped_column(String(180))
    sample_answer: Mapped[str | None] = mapped_column(String(700))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    interview_session: Mapped[InterviewSession] = relationship(back_populates="questions")
    answer: Mapped[InterviewAnswer | None] = relationship(
        back_populates="question",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )


class InterviewAnswer(Base):
    """Optional written response and progress flags for one question."""

    __tablename__ = "interview_answers"
    question_id: Mapped[UUID] = mapped_column(
        PostgreSQLUUID(as_uuid=True),
        ForeignKey(
            "interview_questions.id",
            name="fk_interview_answers_question_id_questions",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )
    answer_text: Mapped[str | None] = mapped_column(Text)
    is_practiced: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    hint_viewed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    sample_answer_viewed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    question: Mapped[InterviewQuestion] = relationship(back_populates="answer")


class SkillReview(Base):
    """Per-analysis review state that does not alter the match score."""

    __tablename__ = "skill_reviews"
    __table_args__ = (
        UniqueConstraint(
            "analysis_id",
            "skill_key",
            name="uq_skill_reviews_analysis_skill",
        ),
        ForeignKeyConstraint(
            ["user_id", "analysis_id"],
            ["analyses.user_id", "analyses.id"],
            name="fk_skill_reviews_user_analysis",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "length(btrim(skill_key)) > 0 AND skill_key = lower(skill_key)",
            name="ck_skill_reviews_skill_key",
        ),
        CheckConstraint(
            "length(btrim(skill_name)) > 0",
            name="ck_skill_reviews_skill_name",
        ),
        Index("ix_skill_reviews_user_analysis", "user_id", "analysis_id"),
    )

    id: Mapped[UUID] = _uuid_primary_key()
    user_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    analysis_id: Mapped[UUID] = mapped_column(PostgreSQLUUID(as_uuid=True), nullable=False)
    skill_key: Mapped[str] = mapped_column(Text, nullable=False)
    skill_name: Mapped[str] = mapped_column(Text, nullable=False)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    analysis: Mapped[Analysis] = relationship(back_populates="skill_reviews")

