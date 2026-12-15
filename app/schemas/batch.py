"""Pydantic schemas for Batch inventory records."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.enums import BatchStatus
from app.schemas.validators import (
    ExactDate,
    IdentifierStr,
    MoneyDecimal,
    QuantityDecimal,
)


class BatchCreate(BaseModel):
    """Input schema for creating a medicine batch record."""

    medicine_id: UUID
    supplier_id: UUID | None = None
    batch_number: IdentifierStr
    manufacturing_date: ExactDate | None = None
    expiry_date: ExactDate
    received_date: ExactDate
    sellable_quantity: QuantityDecimal = Decimal("0.000")
    quarantined_quantity: QuantityDecimal = Decimal("0.000")
    blocked_quantity: QuantityDecimal = Decimal("0.000")
    purchase_cost_reference: MoneyDecimal | None = None
    selling_price: MoneyDecimal | None = None
    status: BatchStatus = BatchStatus.ACTIVE

    @model_validator(mode="after")
    def _validate_dates(self) -> "BatchCreate":
        if self.manufacturing_date is not None and self.manufacturing_date > self.expiry_date:
            raise ValueError("manufacturing_date cannot be after expiry_date.")
        return self


class BatchUpdate(BaseModel):
    """Controlled update schema for batch pricing or operational status."""

    selling_price: MoneyDecimal | None = None
    status: BatchStatus | None = None
    block_reason: str | None = None


class BatchRead(BaseModel):
    """Full batch read schema (for ADMIN/MANAGER/AUDITOR roles)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    medicine_id: UUID
    supplier_id: UUID | None
    batch_number: str
    manufacturing_date: ExactDate | None
    expiry_date: ExactDate
    received_date: ExactDate
    sellable_quantity: QuantityDecimal
    quarantined_quantity: QuantityDecimal
    blocked_quantity: QuantityDecimal
    purchase_cost_reference: MoneyDecimal | None
    selling_price: MoneyDecimal | None
    status: BatchStatus
    block_reason: str | None
    created_at: datetime
    updated_at: datetime


class BatchReadPublic(BaseModel):
    """Cost-redacted batch read schema (safe for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    medicine_id: UUID
    supplier_id: UUID | None
    batch_number: str
    manufacturing_date: ExactDate | None
    expiry_date: ExactDate
    received_date: ExactDate
    sellable_quantity: QuantityDecimal
    quarantined_quantity: QuantityDecimal
    blocked_quantity: QuantityDecimal
    selling_price: MoneyDecimal | None
    status: BatchStatus
    block_reason: str | None
    created_at: datetime
    updated_at: datetime
