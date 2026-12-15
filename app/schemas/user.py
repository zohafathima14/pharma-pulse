"""Pydantic schemas for User accounts (never exposing password hashes)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import UserRole
from app.schemas.validators import strip_non_empty


class UserCreate(BaseModel):
    """Input schema for creating an operator user account."""

    username: str = Field(min_length=3, max_length=64)
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=12, max_length=128)
    role: UserRole
    is_active: bool = True

    @field_validator("username")
    @classmethod
    def _normalize_username(cls, value: str) -> str:
        return strip_non_empty(value).lower()

    @field_validator("full_name")
    @classmethod
    def _clean_full_name(cls, value: str) -> str:
        return strip_non_empty(value)


class UserUpdate(BaseModel):
    """Partial update schema for managing user roles or active status."""

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: UserRole | None = None
    is_active: bool | None = None

    @field_validator("full_name")
    @classmethod
    def _clean_full_name(cls, value: str | None) -> str | None:
        return strip_non_empty(value) if value is not None else None


class UserRead(BaseModel):
    """Public/admin read schema explicitly excluding password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    full_name: str
    role: UserRole
    is_active: bool
    locked_until: datetime | None
    created_at: datetime
    updated_at: datetime
