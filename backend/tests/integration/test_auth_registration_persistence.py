"""Opt-in checks for registration persistence in the isolated test database."""

import os
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_config import AuthSettings
from app.models import User
from app.security.passwords import verify_password
from app.services.registration_service import DuplicateEmailError, register_user


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_DATABASE_INTEGRATION_TESTS") != "1",
        reason="Set RUN_DATABASE_INTEGRATION_TESTS=1 to use the isolated PostgreSQL test DB.",
    ),
]


def test_registration_persists_public_account_and_argon2id_hash(
    database_session: Session,
):
    password = "synthetic integration password with spaces"
    email = f"registration-{uuid4().hex}@example.com"
    settings = AuthSettings(_env_file=None, app_env="testing")

    result = register_user(
        database_session,
        full_name="Synthetic Registration User",
        email=email,
        password=password,
        settings=settings,
    )

    stored_user = database_session.scalar(
        select(User).where(User.email_normalized == email)
    )
    assert stored_user is not None
    assert result.id == stored_user.id
    assert result.email == email
    assert stored_user.password_hash.startswith("$argon2id$")
    assert password not in stored_user.password_hash
    assert verify_password(password, stored_user.password_hash)


def test_database_unique_constraint_rejects_duplicate_normalized_email(
    database_session: Session,
):
    email = f"constraint-{uuid4().hex}@example.com"
    settings = AuthSettings(_env_file=None, app_env="testing")
    register_user(
        database_session,
        full_name="Synthetic Original User",
        email=email,
        password="synthetic integration password",
        settings=settings,
    )

    with pytest.raises(IntegrityError):
        with database_session.begin_nested():
            database_session.add(
                User(
                    full_name="Synthetic Duplicate User",
                    email_normalized=email,
                    password_hash="$argon2id$synthetic-placeholder",
                )
            )
            database_session.flush()

    count = database_session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.email_normalized == email)
    )
    assert count == 1


def test_duplicate_registration_does_not_create_a_partial_account(
    database_session: Session,
):
    email = f"partial-{uuid4().hex}@example.com"
    settings = AuthSettings(_env_file=None, app_env="testing")
    register_user(
        database_session,
        full_name="Synthetic Existing User",
        email=email,
        password="synthetic integration password",
        settings=settings,
    )

    with pytest.raises(DuplicateEmailError):
        register_user(
            database_session,
            full_name="Synthetic Duplicate User",
            email=email.upper(),
            password="another synthetic integration password",
            settings=settings,
        )

    count = database_session.scalar(
        select(func.count())
        .select_from(User)
        .where(User.email_normalized == email)
    )
    assert count == 1
