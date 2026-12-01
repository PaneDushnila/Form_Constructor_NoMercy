from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, field_validator

from .forms import APIModel

USERNAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,31}$"


class RegisterRequest(APIModel):
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_PATTERN)
    password: SecretStr = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=80)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str) -> str:
        return value.strip()


class LoginRequest(APIModel):
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_PATTERN)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().lower()


class ProfileUpdateRequest(APIModel):
    username: str | None = Field(
        default=None, min_length=3, max_length=32, pattern=USERNAME_PATTERN
    )
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str | None) -> str | None:
        return value.strip().lower() if value is not None else None

    @field_validator("display_name")
    @classmethod
    def normalize_display_name(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class PasswordChangeRequest(APIModel):
    current_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=8, max_length=128)


class AuthProfileResponse(APIModel):
    author_id: UUID | None
    authenticated: bool
    mode: Literal["anonymous", "account"]
    username: str | None
    display_name: str | None
    created_at: str | None
    active_sessions: int


class AuthSessionResponse(APIModel):
    id: UUID
    created_at: str
    expires_at: str
    user_agent: str | None
    current: bool


class AuthSessionListResponse(APIModel):
    items: list[AuthSessionResponse]
