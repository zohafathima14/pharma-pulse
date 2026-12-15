"""Pydantic schemas for Purchase and PurchaseLine records with cost redaction."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.pricing import TaxCalculationMode
from app.models.enums import DiscountType, PurchaseStatus
from app.schemas.validators import (
    ExactDate,
    GstRateDecimal,
    IdentifierStr,
    MoneyDecimal,
    PositiveQuantityDecimal,
    QuantityDecimal,
    strip_non_empty,
)


def _validate_discount_rule(discount_type: DiscountType, discount_value: Decimal) -> None:
    if discount_type == DiscountType.NONE and discount_value != Decimal("0"):
        raise ValueError("discount_value must be 0 when discount_type is NONE.")
    if discount_type == DiscountType.PERCENTAGE and discount_value > Decimal("100"):
        raise ValueError("Percentage discount_value cannot exceed 100.")


class PurchaseLineCreate(BaseModel):
    """Input schema for adding a medicine batch line to a draft purchase."""

    medicine_id: UUID
    batch_number: IdentifierStr
    manufacturing_date: ExactDate | None = None
    expiry_date: ExactDate
    ordered_quantity: PositiveQuantityDecimal | None = None
    received_quantity: QuantityDecimal | None = None
    unit_cost: MoneyDecimal
    gst_rate: GstRateDecimal = Field(default=Decimal("0.00"))
    tax_amount: MoneyDecimal | None = None
    tax_mode: TaxCalculationMode = TaxCalculationMode.EXCLUSIVE
    discount_type: DiscountType = DiscountType.NONE
    discount_value: MoneyDecimal = Field(default=Decimal("0.0000"))

    @model_validator(mode="after")
    def _validate_line(self) -> "PurchaseLineCreate":
        if self.ordered_quantity is None and self.received_quantity is None:
            raise ValueError("Either ordered_quantity or received_quantity must be provided.")
        if self.ordered_quantity is None:
            if self.received_quantity is None or self.received_quantity <= Decimal("0"):
                raise ValueError("received_quantity must be greater than 0.")
            self.ordered_quantity = self.received_quantity
        if self.received_quantity is None:
            self.received_quantity = self.ordered_quantity

        if self.manufacturing_date is not None and self.manufacturing_date > self.expiry_date:
            raise ValueError("manufacturing_date cannot be after expiry_date.")
        _validate_discount_rule(self.discount_type, self.discount_value)
        return self


class PurchaseLineUpdate(BaseModel):
    """Partial update schema for a line on a DRAFT purchase."""

    batch_number: IdentifierStr | None = None
    manufacturing_date: ExactDate | None = None
    expiry_date: ExactDate | None = None
    ordered_quantity: PositiveQuantityDecimal | None = None
    received_quantity: QuantityDecimal | None = None
    unit_cost: MoneyDecimal | None = None
    gst_rate: GstRateDecimal | None = None
    tax_amount: MoneyDecimal | None = None
    tax_mode: TaxCalculationMode | None = None
    discount_type: DiscountType | None = None
    discount_value: MoneyDecimal | None = None


class PurchaseCreate(BaseModel):
    """Input schema for creating a draft supplier purchase."""

    purchase_reference: IdentifierStr
    supplier_id: UUID
    purchase_date: ExactDate
    invoice_reference: IdentifierStr
    invoice_date: ExactDate | None = None
    discount_type: DiscountType = DiscountType.NONE
    discount_value: MoneyDecimal = Field(default=Decimal("0.0000"))
    notes: str | None = Field(default=None, max_length=2000)
    lines: list[PurchaseLineCreate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_header(self) -> "PurchaseCreate":
        _validate_discount_rule(self.discount_type, self.discount_value)
        return self


class PurchaseUpdate(BaseModel):
    """Partial update schema for DRAFT purchase metadata (lifecycle changes use action routes)."""

    purchase_date: ExactDate | None = None
    invoice_reference: IdentifierStr | None = None
    invoice_date: ExactDate | None = None
    discount_type: DiscountType | None = None
    discount_value: MoneyDecimal | None = None
    notes: str | None = Field(default=None, max_length=2000)


class PurchaseCancelRequest(BaseModel):
    """Reason payload for cancelling a DRAFT purchase."""

    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)


class PurchaseLineRead(BaseModel):
    """Full purchase receipt line read schema (for ADMIN/MANAGER/AUDITOR)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    purchase_id: UUID
    medicine_id: UUID
    batch_id: UUID | None
    batch_number: str
    manufacturing_date: ExactDate | None
    expiry_date: ExactDate
    ordered_quantity: PositiveQuantityDecimal
    received_quantity: QuantityDecimal
    unit_cost: MoneyDecimal
    gst_rate: GstRateDecimal
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    line_total: MoneyDecimal
    created_at: datetime


class PurchaseLineReadPublic(BaseModel):
    """Cost-redacted purchase line read schema (for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    purchase_id: UUID
    medicine_id: UUID
    batch_id: UUID | None
    batch_number: str
    manufacturing_date: ExactDate | None
    expiry_date: ExactDate
    ordered_quantity: PositiveQuantityDecimal
    received_quantity: QuantityDecimal
    created_at: datetime


class PurchaseRead(BaseModel):
    """Full purchase read schema with costs and totals (for ADMIN/MANAGER/AUDITOR)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    purchase_reference: str
    supplier_id: UUID
    supplier_snapshot: dict[str, Any]
    purchase_date: ExactDate
    invoice_reference: str
    invoice_date: ExactDate | None
    status: PurchaseStatus
    subtotal: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    total_amount: MoneyDecimal
    notes: str | None
    created_by: UUID
    received_by: UUID | None
    cancelled_by: UUID | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime
    posted_at: datetime | None
    received_at: datetime | None
    cancelled_at: datetime | None
    lines: list[PurchaseLineRead] = Field(default_factory=list)


class PurchaseReadPublic(BaseModel):
    """Cost-redacted purchase read schema (for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    purchase_reference: str
    supplier_id: UUID
    supplier_snapshot: dict[str, Any]
    purchase_date: ExactDate
    invoice_reference: str
    invoice_date: ExactDate | None
    status: PurchaseStatus
    notes: str | None
    created_by: UUID
    received_by: UUID | None
    cancelled_by: UUID | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime
    posted_at: datetime | None
    received_at: datetime | None
    cancelled_at: datetime | None
    lines: list[PurchaseLineReadPublic] = Field(default_factory=list)
