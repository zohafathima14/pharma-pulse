"""Pydantic schemas for authentication, session introspection, and password changes."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.schemas.user import UserRead
from app.schemas.validators import strip_non_empty


class LoginRequest(BaseModel):
    """Username and password credentials payload."""

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return strip_non_empty(value).lower()


class TokenResponse(BaseModel):
    """Access token response (refresh token is issued solely via HttpOnly cookie)."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 (OAuth2 token type, not a secret)
    expires_in: int
    csrf_token: str
    user: UserRead


class CurrentUserResponse(BaseModel):
    """Authenticated user profile and effective RBAC permission list."""

    user: UserRead
    permissions: list[str]


class ChangePasswordRequest(BaseModel):
    """Authenticated user password rotation payload."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)


class MessageResponse(BaseModel):
    """Simple operational confirmation response."""

    message: str


class SessionRevocationResponse(BaseModel):
    """Summary returned after revoking active user sessions."""

    user_id: UUID
    revoked_count: int
    message: str
