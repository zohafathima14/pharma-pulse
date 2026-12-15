"""Pydantic schemas for Supplier master records."""

import re
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.validators import OptionalGstinStr, strip_non_empty

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_optional_email(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _EMAIL_RE.match(cleaned):
        raise ValueError("Invalid email address format.")
    return cleaned.lower()


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class SupplierCreate(BaseModel):
    """Input schema for creating a supplier."""

    name: str = Field(min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    gstin: OptionalGstinStr = None
    is_active: bool = True

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        return strip_non_empty(value)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str | None) -> str | None:
        return _validate_optional_email(value)

    @field_validator("contact_person", "phone", "address")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class SupplierUpdate(BaseModel):
    """Partial update schema for a supplier."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_person: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=255)
    address: str | None = None
    gstin: OptionalGstinStr = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return strip_non_empty(value)

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str | None) -> str | None:
        return _validate_optional_email(value)

    @field_validator("contact_person", "phone", "address")
    @classmethod
    def _clean_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class SupplierRead(BaseModel):
    """Read schema for supplier records."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    contact_person: str | None
    phone: str | None
    email: str | None
    address: str | None
    gstin: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
