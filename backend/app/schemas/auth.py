"""Typed request and response models for account authentication."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, field_validator


class RegistrationRequest(BaseModel):
    """Public registration input; privileged account fields are forbidden."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "full_name": "Jordan Example",
                    "email": "jordan@example.com",
                    "password": "Synthetic phrase with spaces 42!",
                }
            ]
        },
    )

    full_name: str = Field(min_length=1, max_length=150)
    email: EmailStr = Field(max_length=320)
    password: SecretStr = Field(
        description="Must meet the configured password length policy. Never returned.",
        examples=["Synthetic phrase with spaces 42!"],
    )

    @field_validator("full_name", mode="before")
    @classmethod
    def trim_and_require_name(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        name = value.strip()
        if not name:
            raise ValueError("Full name is required.")
        return name

    @field_validator("email", mode="before")
    @classmethod
    def trim_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginRequest(BaseModel):
    """Login input; password whitespace is significant and never serialized."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=320)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def trim_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class RegisteredUserResponse(BaseModel):
    """Public registration result; never includes password or session fields."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    full_name: str
    email: EmailStr
    created_at: datetime


class CsrfTokenResponse(BaseModel):
    """CSRF token held by the browser client in memory, never in storage."""

    csrf_token: str
