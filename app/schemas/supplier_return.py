"""Pydantic schemas for SupplierReturn and SupplierReturnLine records."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SupplierReturnStatus
from app.schemas.validators import (
    ExactDate,
    IdentifierStr,
    MoneyDecimal,
    PositiveQuantityDecimal,
    strip_non_empty,
)


class SupplierReturnLineCreate(BaseModel):
    """Input schema for returning unconsumed receipt-lot stock to supplier."""

    purchase_line_id: UUID
    returned_quantity: PositiveQuantityDecimal


class SupplierReturnCreate(BaseModel):
    """Input schema for creating a posted supplier purchase return."""

    return_reference: IdentifierStr
    return_date: ExactDate | None = None
    return_reason: str = Field(min_length=3, max_length=1000)
    lines: list[SupplierReturnLineCreate] = Field(min_length=1)

    @field_validator("return_reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)


class SupplierReturnLineRead(BaseModel):
    """Full supplier return line view including original purchase cost & values."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_return_id: UUID
    purchase_line_id: UUID
    medicine_id: UUID
    batch_id: UUID
    returned_quantity: PositiveQuantityDecimal
    unit_cost: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    line_total: MoneyDecimal
    created_at: datetime


class SupplierReturnLineReadPublic(BaseModel):
    """STAFF-safe supplier return line omitting purchase cost and credit value."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    supplier_return_id: UUID
    purchase_line_id: UUID
    medicine_id: UUID
    batch_id: UUID
    returned_quantity: PositiveQuantityDecimal
    created_at: datetime


class SupplierReturnRead(BaseModel):
    """Full supplier purchase return header view (ADMIN / MANAGER / AUDITOR)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    return_reference: str
    purchase_id: UUID
    supplier_id: UUID
    return_date: ExactDate
    return_reason: str
    status: SupplierReturnStatus
    subtotal_amount: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    total_return_value: MoneyDecimal
    created_by: UUID
    created_at: datetime
    lines: list[SupplierReturnLineRead] = Field(default_factory=list)


class SupplierReturnReadPublic(BaseModel):
    """STAFF-safe supplier return view omitting internal cost values."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    return_reference: str
    purchase_id: UUID
    supplier_id: UUID
    return_date: ExactDate
    return_reason: str
    status: SupplierReturnStatus
    created_by: UUID
    created_at: datetime
    lines: list[SupplierReturnLineReadPublic] = Field(default_factory=list)
