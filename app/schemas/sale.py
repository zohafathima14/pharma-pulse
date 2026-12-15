"""Pydantic schemas for Sale, SaleLine, SaleAllocation, Preview, and Invoice responses."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.pricing import TaxCalculationMode
from app.models.enums import DiscountType, SaleStatus
from app.schemas.validators import (
    ExactDate,
    GstRateDecimal,
    IdentifierStr,
    MoneyDecimal,
    PositiveQuantityDecimal,
    strip_non_empty,
)


def _validate_discount(discount_type: DiscountType, discount_value: Decimal) -> None:
    if discount_type == DiscountType.NONE and discount_value != Decimal("0"):
        raise ValueError("discount_value must be 0 when discount_type is NONE.")
    if discount_type == DiscountType.PERCENTAGE and discount_value > Decimal("100"):
        raise ValueError("Percentage discount_value cannot exceed 100.")


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class BatchOverrideInput(BaseModel):
    """Optional authorized override to pick a specific eligible batch instead of FEFO."""

    batch_id: UUID
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def _clean_reason(self) -> "BatchOverrideInput":
        self.reason = strip_non_empty(self.reason)
        return self


class SaleLineCreate(BaseModel):
    """Input schema for a medicine line item in a sale."""

    medicine_id: UUID
    requested_quantity: PositiveQuantityDecimal
    unit_price: MoneyDecimal
    gst_rate: GstRateDecimal = Field(default=Decimal("0.00"))
    tax_amount: MoneyDecimal | None = None
    tax_mode: TaxCalculationMode = TaxCalculationMode.EXCLUSIVE
    discount_type: DiscountType = DiscountType.NONE
    discount_value: MoneyDecimal = Field(default=Decimal("0.0000"))
    batch_override: BatchOverrideInput | None = None

    @model_validator(mode="after")
    def _validate_line(self) -> "SaleLineCreate":
        _validate_discount(self.discount_type, self.discount_value)
        return self


class SaleLineUpdate(BaseModel):
    """Partial update schema for a line on a DRAFT sale."""

    requested_quantity: PositiveQuantityDecimal | None = None
    unit_price: MoneyDecimal | None = None
    gst_rate: GstRateDecimal | None = None
    tax_amount: MoneyDecimal | None = None
    tax_mode: TaxCalculationMode | None = None
    discount_type: DiscountType | None = None
    discount_value: MoneyDecimal | None = None
    batch_override: BatchOverrideInput | None = None
    clear_batch_override: bool = False


class SaleCreate(BaseModel):
    """Input schema for creating a DRAFT sale (with optional walk-in customer info)."""

    sale_reference: IdentifierStr
    sale_date: ExactDate | None = None
    customer_name: str | None = Field(default=None, max_length=120)
    customer_phone: str | None = Field(default=None, max_length=32)
    customer_reference: str | None = Field(default=None, max_length=64)
    discount_type: DiscountType = DiscountType.NONE
    discount_value: MoneyDecimal = Field(default=Decimal("0.0000"))
    notes: str | None = Field(default=None, max_length=2000)
    items: list[SaleLineCreate] = Field(default_factory=list)

    @field_validator("customer_name", "customer_phone", "customer_reference")
    @classmethod
    def _clean_customer(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def _validate_sale(self) -> "SaleCreate":
        _validate_discount(self.discount_type, self.discount_value)
        return self


class SaleUpdate(BaseModel):
    """Partial update schema for DRAFT sale metadata."""

    sale_date: ExactDate | None = None
    customer_name: str | None = Field(default=None, max_length=120)
    customer_phone: str | None = Field(default=None, max_length=32)
    customer_reference: str | None = Field(default=None, max_length=64)
    discount_type: DiscountType | None = None
    discount_value: MoneyDecimal | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("customer_name", "customer_phone", "customer_reference")
    @classmethod
    def _clean_customer(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class SaleReasonRequest(BaseModel):
    """Mandatory reason payload for cancelling or reversing a sale."""

    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)


class SaleAllocationRead(BaseModel):
    """Full allocation schema including originating purchase lot and COGS."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_line_id: UUID
    batch_id: UUID
    purchase_line_id: UUID | None
    allocated_quantity: PositiveQuantityDecimal
    unit_cost_reference: MoneyDecimal | None
    line_cogs: MoneyDecimal
    fefo_overridden: bool
    override_reason: str | None
    created_at: datetime


class SaleAllocationReadPublic(BaseModel):
    """Cost-redacted allocation schema (for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_line_id: UUID
    batch_id: UUID
    allocated_quantity: PositiveQuantityDecimal
    fefo_overridden: bool
    override_reason: str | None
    created_at: datetime


class SaleLineRead(BaseModel):
    """Full sale line schema with full allocation cost details."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_id: UUID
    medicine_id: UUID
    requested_quantity: PositiveQuantityDecimal
    unit_price: MoneyDecimal
    gst_rate: GstRateDecimal
    tax_mode: TaxCalculationMode
    is_tax_explicit: bool
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    line_total: MoneyDecimal
    override_batch_id: UUID | None
    override_reason: str | None
    created_at: datetime
    allocations: list[SaleAllocationRead] = Field(default_factory=list)


class SaleLineReadPublic(BaseModel):
    """Cost-redacted sale line schema (for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_id: UUID
    medicine_id: UUID
    requested_quantity: PositiveQuantityDecimal
    unit_price: MoneyDecimal
    gst_rate: GstRateDecimal
    tax_mode: TaxCalculationMode
    is_tax_explicit: bool
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    line_total: MoneyDecimal
    override_batch_id: UUID | None
    override_reason: str | None
    created_at: datetime
    allocations: list[SaleAllocationReadPublic] = Field(default_factory=list)


class SaleRead(BaseModel):
    """Full sale schema including COGS and gross profit (ADMIN/MANAGER/AUDITOR)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_reference: str
    sale_date: ExactDate
    status: SaleStatus
    customer_name: str | None
    customer_phone: str | None
    customer_reference: str | None
    gross_sales: MoneyDecimal
    subtotal: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    total_cogs: MoneyDecimal
    gross_profit: Decimal
    notes: str | None
    created_by: UUID
    posted_by: UUID | None
    cancelled_by: UUID | None
    reversed_by: UUID | None
    cancel_reason: str | None
    reversal_reason: str | None
    created_at: datetime
    updated_at: datetime
    posted_at: datetime | None
    cancelled_at: datetime | None
    reversed_at: datetime | None
    lines: list[SaleLineRead] = Field(default_factory=list)


class SaleReadPublic(BaseModel):
    """Cost/profit-redacted sale schema (for STAFF role)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_reference: str
    sale_date: ExactDate
    status: SaleStatus
    customer_name: str | None
    customer_phone: str | None
    customer_reference: str | None
    gross_sales: MoneyDecimal
    subtotal: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_type: DiscountType
    discount_value: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    notes: str | None
    created_by: UUID
    posted_by: UUID | None
    cancelled_by: UUID | None
    reversed_by: UUID | None
    cancel_reason: str | None
    reversal_reason: str | None
    created_at: datetime
    updated_at: datetime
    posted_at: datetime | None
    cancelled_at: datetime | None
    reversed_at: datetime | None
    lines: list[SaleLineReadPublic] = Field(default_factory=list)


class SalePreviewAllocation(BaseModel):
    """Projected batch + lot allocation slice in a dry-run sale preview."""

    batch_id: UUID
    batch_number: str
    expiry_date: ExactDate
    purchase_line_id: UUID | None
    allocated_quantity: PositiveQuantityDecimal
    unit_cost: MoneyDecimal
    line_cogs: MoneyDecimal
    fefo_overridden: bool
    override_reason: str | None


class SalePreviewAllocationPublic(BaseModel):
    """Cost-redacted dry-run allocation slice (for STAFF)."""

    batch_id: UUID
    batch_number: str
    expiry_date: ExactDate
    allocated_quantity: PositiveQuantityDecimal
    fefo_overridden: bool
    override_reason: str | None


class SalePreviewLine(BaseModel):
    """Dry-run preview for a single sale line."""

    sale_line_id: UUID
    medicine_id: UUID
    requested_quantity: PositiveQuantityDecimal
    allocations: list[SalePreviewAllocation]


class SalePreviewLinePublic(BaseModel):
    """Cost-redacted dry-run preview for a single sale line."""

    sale_line_id: UUID
    medicine_id: UUID
    requested_quantity: PositiveQuantityDecimal
    allocations: list[SalePreviewAllocationPublic]


class SalePreviewResponse(BaseModel):
    """Full dry-run FEFO/FIFO preview response including projected COGS & gross profit."""

    sale_id: UUID
    sale_reference: str
    business_date: ExactDate
    gross_sales: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    projected_cogs: MoneyDecimal
    projected_gross_profit: Decimal
    lines: list[SalePreviewLine]


class SalePreviewResponsePublic(BaseModel):
    """Cost/profit-redacted dry-run preview response (for STAFF)."""

    sale_id: UUID
    sale_reference: str
    business_date: ExactDate
    gross_sales: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    lines: list[SalePreviewLinePublic]


class SaleInvoiceLine(BaseModel):
    """Invoice line item representation."""

    sale_line_id: UUID
    medicine_id: UUID
    medicine_code: str
    medicine_name: str
    unit_of_measurement: str
    quantity: PositiveQuantityDecimal
    unit_price: MoneyDecimal
    gst_rate: GstRateDecimal
    tax_mode: TaxCalculationMode
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    line_total: MoneyDecimal
    batches: list[str]


class SaleInvoiceRead(BaseModel):
    """Customer invoice view including internal COGS/gross profit (ADMIN/MANAGER/AUDITOR)."""

    sale_id: UUID
    sale_reference: str
    sale_date: ExactDate
    status: SaleStatus
    pharmacy_name: str
    customer_name: str | None
    customer_phone: str | None
    customer_reference: str | None
    gross_sales: MoneyDecimal
    subtotal: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    total_cogs: MoneyDecimal
    gross_profit: Decimal
    posted_at: datetime | None
    lines: list[SaleInvoiceLine]


class SaleInvoiceReadPublic(BaseModel):
    """Cost/profit-redacted customer invoice view (for STAFF)."""

    sale_id: UUID
    sale_reference: str
    sale_date: ExactDate
    status: SaleStatus
    pharmacy_name: str
    customer_name: str | None
    customer_phone: str | None
    customer_reference: str | None
    gross_sales: MoneyDecimal
    subtotal: MoneyDecimal
    revenue_excl_tax: MoneyDecimal
    tax_amount: MoneyDecimal
    discount_amount: MoneyDecimal
    grand_total: MoneyDecimal
    posted_at: datetime | None
    lines: list[SaleInvoiceLine]
