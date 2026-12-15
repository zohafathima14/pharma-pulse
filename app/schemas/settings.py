"""Pydantic schemas for PharmacySettings."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from app.schemas.validators import GstRateDecimal, strip_non_empty


def _validate_timezone(tz_name: str) -> str:
    cleaned = strip_non_empty(tz_name)
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA timezone: {cleaned}") from exc
    return cleaned


class PharmacySettingsCreate(BaseModel):
    """Input schema for initializing pharmacy operational settings."""

    pharmacy_name: str = Field(min_length=1, max_length=200)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    expiry_warning_days: int = Field(default=90, gt=0, le=3650)
    expiry_critical_days: int = Field(default=30, gt=0, le=3650)
    expiry_urgent_days: int = Field(default=7, gt=0, le=3650)
    default_gst_rate: GstRateDecimal = Field(default=Decimal("0.00"))
    allow_fractional_quantities: bool = False

    @field_validator("pharmacy_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        return strip_non_empty(value)

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        return _validate_timezone(value)

    @model_validator(mode="after")
    def _check_thresholds(self) -> "PharmacySettingsCreate":
        if self.expiry_urgent_days > self.expiry_critical_days:
            raise ValueError("expiry_urgent_days must be <= expiry_critical_days.")
        if self.expiry_critical_days > self.expiry_warning_days:
            raise ValueError("expiry_critical_days must be <= expiry_warning_days.")
        return self


class PharmacySettingsUpdate(BaseModel):
    """Partial update schema for pharmacy operational settings."""

    pharmacy_name: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    expiry_warning_days: int | None = Field(default=None, gt=0, le=3650)
    expiry_critical_days: int | None = Field(default=None, gt=0, le=3650)
    expiry_urgent_days: int | None = Field(default=None, gt=0, le=3650)
    default_gst_rate: GstRateDecimal | None = None
    allow_fractional_quantities: bool | None = None

    @field_validator("pharmacy_name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        return strip_non_empty(value) if value is not None else None

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str | None) -> str | None:
        return _validate_timezone(value) if value is not None else None


class PharmacySettingsRead(BaseModel):
    """Read schema for pharmacy operational settings."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    pharmacy_name: str
    timezone: str
    expiry_warning_days: int
    expiry_critical_days: int
    expiry_urgent_days: int
    default_gst_rate: GstRateDecimal
    allow_fractional_quantities: bool
    updated_by: UUID | None
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def urgent_days(self) -> int:
        """URGENT window cutoff (0..N days remaining; default 7)."""
        return self.expiry_urgent_days

    @computed_field  # type: ignore[prop-decorator]
    @property
    def warning_days(self) -> int:
        """WARNING window cutoff mapped from legacy expiry_critical_days (default 30)."""
        return self.expiry_critical_days

    @computed_field  # type: ignore[prop-decorator]
    @property
    def upcoming_days(self) -> int:
        """UPCOMING window cutoff mapped from legacy expiry_warning_days (default 90)."""
        return self.expiry_warning_days
