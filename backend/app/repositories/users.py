"""User persistence functions for account workflows."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User


def find_user_by_normalized_email(session: Session, email: str) -> User | None:
    """Look up a user by the canonical, lowercase email value."""
    statement = select(User).where(User.email_normalized == email)
    return session.scalar(statement)


def add_user(
    session: Session,
    *,
    full_name: str,
    normalized_email: str,
    password_hash: str,
) -> User:
    """Add and flush a user so PostgreSQL-generated fields are available."""
    user = User(
        full_name=full_name,
        email_normalized=normalized_email,
        password_hash=password_hash,
    )
    session.add(user)
    session.flush()
    return user
