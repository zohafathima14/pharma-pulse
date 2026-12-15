"""Pydantic schemas for Medicine master records."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.validators import IdentifierStr, QuantityDecimal, strip_non_empty


class MedicineCreate(BaseModel):
    """Input schema for creating a medicine catalogue record."""

    medicine_code: IdentifierStr
    name: str = Field(min_length=1, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    brand: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=150)
    category: str | None = Field(default=None, max_length=100)
    dosage_form: str | None = Field(default=None, max_length=64)
    strength: str | None = Field(default=None, max_length=64)
    unit_of_measurement: str = Field(min_length=1, max_length=32)
    barcode: str | None = Field(default=None, max_length=64)
    reorder_level: QuantityDecimal = Field(default=Decimal("0.000"))
    target_stock: QuantityDecimal | None = None
    is_active: bool = True

    @field_validator("name", "unit_of_measurement")
    @classmethod
    def _validate_required_text(cls, value: str) -> str:
        return strip_non_empty(value)


class MedicineUpdate(BaseModel):
    """Partial update schema for a medicine catalogue record."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    generic_name: str | None = Field(default=None, max_length=200)
    brand: str | None = Field(default=None, max_length=120)
    manufacturer: str | None = Field(default=None, max_length=150)
    category: str | None = Field(default=None, max_length=100)
    dosage_form: str | None = Field(default=None, max_length=64)
    strength: str | None = Field(default=None, max_length=64)
    unit_of_measurement: str | None = Field(default=None, min_length=1, max_length=32)
    barcode: str | None = Field(default=None, max_length=64)
    reorder_level: QuantityDecimal | None = None
    target_stock: QuantityDecimal | None = None
    is_active: bool | None = None

    @field_validator("name", "unit_of_measurement")
    @classmethod
    def _validate_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return strip_non_empty(value)


class MedicineRead(BaseModel):
    """Read schema for medicine catalogue records."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    medicine_code: str
    name: str
    generic_name: str | None
    brand: str | None
    manufacturer: str | None
    category: str | None
    dosage_form: str | None
    strength: str | None
    unit_of_measurement: str
    barcode: str | None
    reorder_level: QuantityDecimal
    target_stock: QuantityDecimal | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
