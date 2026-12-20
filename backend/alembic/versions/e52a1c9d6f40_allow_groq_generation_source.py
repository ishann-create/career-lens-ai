"""Allow Groq as an explicitly selected AI guidance provider."""

from typing import Sequence, Union

from alembic import op

revision: str = "e52a1c9d6f40"
down_revision: Union[str, Sequence[str], None] = "cb4b029e4cdd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Permit persisted provenance to identify the Groq provider."""
    op.drop_constraint("ck_recommendations_source", "recommendations", type_="check")
    op.create_check_constraint(
        "ck_recommendations_source", "recommendations",
        "generation_source IN ('ollama', 'groq', 'rule_based_fallback')",
    )
    op.drop_constraint("ck_interview_sessions_source", "interview_sessions", type_="check")
    op.create_check_constraint(
        "ck_interview_sessions_source", "interview_sessions",
        "generation_source IN ('ollama', 'groq', 'rule_based_fallback')",
    )


def downgrade() -> None:
    """Restore the original source values after Groq records are removed."""
    op.drop_constraint("ck_interview_sessions_source", "interview_sessions", type_="check")
    op.create_check_constraint(
        "ck_interview_sessions_source", "interview_sessions",
        "generation_source IN ('ollama', 'rule_based_fallback')",
    )
    op.drop_constraint("ck_recommendations_source", "recommendations", type_="check")
    op.create_check_constraint(
        "ck_recommendations_source", "recommendations",
        "generation_source IN ('ollama', 'rule_based_fallback')",
    )
