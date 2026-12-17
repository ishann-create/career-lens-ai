"""Argon2id password hashing and verification helpers."""

import base64

from argon2 import PasswordHasher, extract_parameters
from argon2.exceptions import (
    HashingError,
    InvalidHashError,
    UnsupportedParametersError,
    VerificationError,
    VerifyMismatchError,
)
from argon2.low_level import Type

from app.core.auth_config import AuthSettings, get_auth_settings


# Argon2-cffi's documented secure default profile: 64 MiB, 3 passes, 4 lanes.
_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


class PasswordPolicyError(ValueError):
    """Raised when a new password violates configured length limits."""


class PasswordSecurityError(RuntimeError):
    """Raised for a password hashing backend failure without sensitive data."""


def _is_well_formed_hash(encoded_hash: str) -> bool:
    """Check PHC structure before native verification to classify corrupt data."""
    if len(encoded_hash) > 255:
        return False
    try:
        parameters = extract_parameters(encoded_hash)
        parts = encoded_hash.split("$")
        encoded_salt = parts[-2]
        encoded_digest = parts[-1]
        salt = base64.b64decode(
            encoded_salt + "=" * (-len(encoded_salt) % 4),
            validate=True,
        )
        digest = base64.b64decode(
            encoded_digest + "=" * (-len(encoded_digest) % 4),
            validate=True,
        )
    except (InvalidHashError, UnsupportedParametersError, ValueError):
        return False

    return (
        len(salt) >= 8
        and len(digest) >= 4
        and len(salt) == parameters.salt_len
        and len(digest) == parameters.hash_len
    )


def validate_password_policy(
    password: str,
    *,
    settings: AuthSettings | None = None,
) -> None:
    """Check password length without trimming or changing its characters."""
    if not isinstance(password, str):
        raise PasswordPolicyError("Password must be text.")
    configured = settings or get_auth_settings()
    length = len(password)
    if length < configured.password_min_length:
        raise PasswordPolicyError(
            f"Password must contain at least {configured.password_min_length} characters."
        )
    if length > configured.password_max_length:
        raise PasswordPolicyError(
            f"Password must contain no more than {configured.password_max_length} characters."
        )


def hash_password(
    password: str,
    *,
    settings: AuthSettings | None = None,
) -> str:
    """Return a salted Argon2id PHC hash for a policy-valid password."""
    validate_password_policy(password, settings=settings)
    try:
        return _PASSWORD_HASHER.hash(password)
    except HashingError:
        raise PasswordSecurityError("Password hashing could not be completed.") from None


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a password without applying today's creation policy to old hashes.

    Mismatches and malformed/unsupported hashes are ordinary failed logins.
    Other Argon2 verification failures are surfaced as a safe operational error.
    """
    if not isinstance(password, str) or not isinstance(encoded_hash, str):
        return False

    # PasswordHasher.verify intentionally does limited parsing and can surface
    # malformed PHC strings as VerificationError. Parse the PHC fields and their
    # Base64 payloads first so corrupt stored data is a safe mismatch.
    if not _is_well_formed_hash(encoded_hash):
        return False

    try:
        return _PASSWORD_HASHER.verify(encoded_hash, password)
    except (VerifyMismatchError, InvalidHashError, UnsupportedParametersError):
        return False
    except VerificationError:
        raise PasswordSecurityError("Password verification could not be completed.") from None


def password_hash_needs_rehash(encoded_hash: str) -> bool:
    """Return whether a valid stored Argon2 hash uses an older profile.

    An unparseable hash is marked for replacement after a future successful
    verification; verification itself still rejects it safely.
    """
    if not isinstance(encoded_hash, str) or len(encoded_hash) > 255:
        return True
    try:
        return _PASSWORD_HASHER.check_needs_rehash(encoded_hash)
    except (InvalidHashError, UnsupportedParametersError):
        return True
    except VerificationError:
        raise PasswordSecurityError("Password hash inspection could not be completed.") from None
