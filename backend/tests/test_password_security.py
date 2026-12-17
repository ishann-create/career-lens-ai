"""Unit tests for Argon2id password policy and safe verification."""

import pytest

from app.core.auth_config import AuthSettings
from app.security.passwords import (
    PasswordPolicyError,
    PasswordSecurityError,
    hash_password,
    password_hash_needs_rehash,
    validate_password_policy,
    verify_password,
)


@pytest.fixture
def auth_settings():
    return AuthSettings(_env_file=None, app_env="development")


def test_password_hash_verifies_correct_and_rejects_incorrect(auth_settings):
    password = "synthetic password with spaces!"
    encoded = hash_password(password, settings=auth_settings)

    assert verify_password(password, encoded) is True
    assert verify_password("different synthetic password", encoded) is False


def test_identical_passwords_receive_independent_argon2id_salts(auth_settings):
    password = "another synthetic strong phrase"

    first = hash_password(password, settings=auth_settings)
    second = hash_password(password, settings=auth_settings)

    assert first != second
    assert first.startswith("$argon2id$")
    assert "m=65536,t=3,p=4" in first
    assert verify_password(password, first)
    assert verify_password(password, second)


def test_password_policy_accepts_minimum_and_maximum_boundaries():
    configured = AuthSettings(
        _env_file=None,
        app_env="development",
        password_min_length=15,
        password_max_length=16,
    )

    validate_password_policy("a" * 15, settings=configured)
    validate_password_policy("a" * 16, settings=configured)
    with pytest.raises(PasswordPolicyError):
        validate_password_policy("a" * 14, settings=configured)
    with pytest.raises(PasswordPolicyError):
        validate_password_policy("a" * 17, settings=configured)


@pytest.mark.parametrize("password", ["", "short", "x" * 129])
def test_empty_short_and_too_long_new_passwords_are_rejected(password, auth_settings):
    with pytest.raises(PasswordPolicyError):
        hash_password(password, settings=auth_settings)


def test_unicode_spaces_and_special_characters_are_preserved(auth_settings):
    password = "  Café 雪 ✨ synthetic!  "
    encoded = hash_password(password, settings=auth_settings)

    assert verify_password(password, encoded)
    assert not verify_password(password.strip(), encoded)


def test_password_is_not_silently_truncated(auth_settings):
    password = "x" * 129

    with pytest.raises(PasswordPolicyError) as error:
        hash_password(password, settings=auth_settings)

    assert password not in str(error.value)


@pytest.mark.parametrize(
    "encoded",
    [
        "",
        "not-an-argon-hash",
        "$argon2id$v=19$bad",
        "$argon2x$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$YWJjZGVm",
        "$argon2id$v=19$m=65536,t=3,p=4$%%%$%%%%",
    ],
)
def test_malformed_hashes_fail_safely(encoded):
    assert verify_password("synthetic password", encoded) is False
    assert password_hash_needs_rehash(encoded) is True


def test_hashes_using_old_argon_parameters_are_marked_for_rehash(auth_settings):
    from argon2 import PasswordHasher
    from argon2.low_level import Type

    old_hasher = PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1, type=Type.ID)
    old_hash = old_hasher.hash("synthetic legacy phrase")

    assert verify_password("synthetic legacy phrase", old_hash)
    assert password_hash_needs_rehash(old_hash) is True


def test_current_password_hash_does_not_need_rehash(auth_settings):
    encoded = hash_password("synthetic current passphrase", settings=auth_settings)

    assert password_hash_needs_rehash(encoded) is False


def test_operational_hash_errors_are_sanitized(monkeypatch):
    from app.security import passwords

    class FailingHasher:
        def hash(self, _password):
            raise passwords.HashingError("synthetic hidden password hash detail")

    monkeypatch.setattr(passwords, "_PASSWORD_HASHER", FailingHasher())
    with pytest.raises(PasswordSecurityError) as error:
        hash_password(
            "synthetic new passphrase",
            settings=AuthSettings(_env_file=None, app_env="development"),
        )

    assert "synthetic hidden" not in str(error.value)
    assert "synthetic new passphrase" not in str(error.value)


def test_operational_verification_errors_are_sanitized(monkeypatch):
    from app.security import passwords

    class FailingHasher:
        def verify(self, _encoded_hash, _password):
            raise passwords.VerificationError("synthetic hidden verification detail")

    monkeypatch.setattr(passwords, "_PASSWORD_HASHER", FailingHasher())
    with pytest.raises(PasswordSecurityError) as error:
        verify_password(
            "synthetic login phrase",
            "$argon2id$v=19$m=65536,t=3,p=4$c29tZXNhbHQ$YWJjZGVmZ2hpamtsbW5vcA",
        )

    assert "synthetic hidden" not in str(error.value)
    assert "synthetic login phrase" not in str(error.value)
    assert "c29tZXNhbHQ" not in str(error.value)
