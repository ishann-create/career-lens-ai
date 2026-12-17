"""Demonstrate Argon2id password hashing."""

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.low_level import Type


def main() -> None:
    password_hasher = PasswordHasher(type=Type.ID)

    password = "ExamplePassword@123"

    first_hash = password_hasher.hash(password)
    second_hash = password_hasher.hash(password)

    print("===== PASSWORD HASHING DEMO =====")
    print("Algorithm: Argon2id")
    print("First hash:", first_hash)
    print("Second hash:", second_hash)
    print("Hashes are different:", first_hash != second_hash)

    print("\n===== PASSWORD VERIFICATION =====")

    correct = password_hasher.verify(first_hash, password)
    print("Correct password accepted:", correct)

    try:
        password_hasher.verify(first_hash, "WrongPassword")
    except VerifyMismatchError:
        print("Incorrect password rejected: True")

    print(
        "Password needs rehash:",
        password_hasher.check_needs_rehash(first_hash),
    )

    print("\nDemonstration completed.")


if __name__ == "__main__":
    main()