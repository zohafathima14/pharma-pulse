"""Pydantic schemas for SaleReturn, lot COGS reversal, and quarantine inspection."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import (
    ReturnApprovalStatus,
    ReturnCondition,
    ReturnInspectionClassification,
    ReturnLineStatus,
)
from app.schemas.validators import (
    ExactDate,
    IdentifierStr,
    MoneyDecimal,
    PositiveQuantityDecimal,
    QuantityDecimal,
    strip_non_empty,
)


class SaleReturnLineCreate(BaseModel):
    """Input schema for recording returned batch units into quarantine."""

    original_sale_line_id: UUID | None = None
    batch_id: UUID
    returned_quantity: PositiveQuantityDecimal
    return_condition: ReturnCondition


class SaleReturnCreate(BaseModel):
    """Input schema for initiating a sale return into quarantine."""

    return_reference: IdentifierStr
    original_sale_id: UUID | None = None
    return_date: ExactDate | None = None
    return_reason: str = Field(min_length=3, max_length=1000)
    lines: list[SaleReturnLineCreate] = Field(min_length=1)

    @field_validator("return_reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)


class SaleReturnLineUpdate(BaseModel):
    """Manager inspection decision update schema for a return line."""

    inspection_status: ReturnLineStatus
    decision_reason: str = Field(min_length=3, max_length=1000)

    @field_validator("decision_reason")
    @classmethod
    def _clean_decision_reason(cls, value: str) -> str:
        return strip_non_empty(value)


class SaleReturnUpdate(BaseModel):
    """Header-level update schema for return approval status."""

    approval_status: ReturnApprovalStatus


class ReturnInspectionLineDecision(BaseModel):
    """Authorized inspection outcome for a quarantined return line."""

    sale_return_line_id: UUID
    classification: ReturnInspectionClassification
    quantity: PositiveQuantityDecimal | None = None
    reason: str | None = Field(default=None, min_length=3, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_line_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return strip_non_empty(value)


class ReturnInspectionCreate(BaseModel):
    """Inspection decision request for one or more lines of a sale return."""

    reason: str = Field(min_length=3, max_length=1000)
    lines: list[ReturnInspectionLineDecision] = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return strip_non_empty(value)

    @model_validator(mode="after")
    def _validate_non_empty_lines(self) -> "ReturnInspectionCreate":
        if not self.lines:
            raise ValueError("At least one inspection decision line is required.")
        return self


class SaleReturnAllocationRead(BaseModel):
    """Lot-level return attribution with originating purchase unit cost & COGS reversed."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_return_line_id: UUID
    sale_allocation_id: UUID
    purchase_line_id: UUID | None
    quantity: PositiveQuantityDecimal
    restocked_quantity: QuantityDecimal
    damaged_quantity: QuantityDecimal
    disposed_quantity: QuantityDecimal
    unit_cost: MoneyDecimal
    cogs_reversed: MoneyDecimal
    created_at: datetime


class SaleReturnLineRead(BaseModel):
    """Full read schema for a sale return line (ADMIN / MANAGER / AUDITOR)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_return_id: UUID
    original_sale_line_id: UUID | None
    batch_id: UUID
    returned_quantity: PositiveQuantityDecimal
    quarantined_quantity: QuantityDecimal
    approved_quantity: QuantityDecimal
    damaged_quantity: QuantityDecimal
    disposed_quantity: QuantityDecimal
    return_condition: ReturnCondition
    inspection_status: ReturnLineStatus
    decision_reason: str | None
    refund_subtotal: MoneyDecimal
    refund_tax: MoneyDecimal
    refund_total: MoneyDecimal
    cogs_reversed: MoneyDecimal
    created_at: datetime
    updated_at: datetime
    return_allocations: list[SaleReturnAllocationRead] = Field(default_factory=list)


class SaleReturnLineReadPublic(BaseModel):
    """STAFF-safe sale return line schema omitting purchase cost and COGS reversal."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_return_id: UUID
    original_sale_line_id: UUID | None
    batch_id: UUID
    returned_quantity: PositiveQuantityDecimal
    quarantined_quantity: QuantityDecimal
    approved_quantity: QuantityDecimal
    damaged_quantity: QuantityDecimal
    disposed_quantity: QuantityDecimal
    return_condition: ReturnCondition
    inspection_status: ReturnLineStatus
    decision_reason: str | None
    refund_subtotal: MoneyDecimal
    refund_tax: MoneyDecimal
    refund_total: MoneyDecimal
    created_at: datetime
    updated_at: datetime


class SaleReturnRead(BaseModel):
    """Full read schema for a sale return header and its inspection lines."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    return_reference: str
    original_sale_id: UUID | None
    return_reason: str
    approval_status: ReturnApprovalStatus
    return_date: ExactDate
    refund_subtotal: MoneyDecimal
    refund_tax: MoneyDecimal
    refund_total: MoneyDecimal
    total_cogs_reversed: MoneyDecimal
    processed_by: UUID
    approved_by: UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    lines: list[SaleReturnLineRead] = Field(default_factory=list)


class SaleReturnReadPublic(BaseModel):
    """STAFF-safe sale return schema omitting internal COGS reversal fields."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    return_reference: str
    original_sale_id: UUID | None
    return_reason: str
    approval_status: ReturnApprovalStatus
    return_date: ExactDate
    refund_subtotal: MoneyDecimal
    refund_tax: MoneyDecimal
    refund_total: MoneyDecimal
    processed_by: UUID
    approved_by: UUID | None
    approved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    lines: list[SaleReturnLineReadPublic] = Field(default_factory=list)


class ReturnInspectionRecordRead(BaseModel):
    """Audit-safe inspection decision history record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sale_return_id: UUID
    sale_return_line_id: UUID
    batch_id: UUID
    classification: ReturnInspectionClassification
    quantity: Decimal
    reason: str
    inspected_by: UUID
    inspected_at: datetime


class ReturnInspectionSummaryRead(BaseModel):
    """Inspection status & decision log for a sale return (with COGS details)."""

    sale_return: SaleReturnRead
    inspections: list[ReturnInspectionRecordRead] = Field(default_factory=list)


class ReturnInspectionSummaryReadPublic(BaseModel):
    """STAFF-safe inspection summary omitting COGS reversal details."""

    sale_return: SaleReturnReadPublic
    inspections: list[ReturnInspectionRecordRead] = Field(default_factory=list)
