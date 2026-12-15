"""Pydantic schemas for read-only inventory reconciliation discrepancy reports."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.validators import MoneyDecimal, QuantityDecimal


class ReconciliationDiscrepancyRead(BaseModel):
    """Individual detected inconsistency across batches, receipts, or ledger entries."""

    code: str
    severity: Literal["CRITICAL", "WARNING"]
    batch_id: UUID | None = None
    batch_number: str | None = None
    medicine_id: UUID | None = None
    purchase_line_id: UUID | None = None
    reference_type: str | None = None
    reference_id: UUID | None = None
    message: str
    expected_value: str | None = None
    actual_value: str | None = None


class BatchReconciliationRead(BaseModel):
    """Full per-batch reconciliation view including receipt valuation (ADMIN / AUDITOR)."""

    batch_id: UUID
    medicine_id: UUID
    batch_number: str
    stored_sellable_quantity: QuantityDecimal
    stored_quarantined_quantity: QuantityDecimal
    stored_blocked_quantity: QuantityDecimal
    ledger_sellable_quantity: Decimal
    ledger_quarantined_quantity: Decimal
    ledger_blocked_quantity: Decimal
    receipt_remaining_quantity: Decimal
    unlinked_sellable_adjustments: Decimal
    expected_receipt_remaining_quantity: Decimal
    receipt_value_remaining: MoneyDecimal
    ledger_entry_count: int
    is_consistent: bool
    discrepancies: list[ReconciliationDiscrepancyRead] = Field(default_factory=list)


class BatchReconciliationOperationalRead(BaseModel):
    """Operational batch reconciliation view omitting financial valuation (MANAGER)."""

    batch_id: UUID
    medicine_id: UUID
    batch_number: str
    stored_sellable_quantity: QuantityDecimal
    stored_quarantined_quantity: QuantityDecimal
    stored_blocked_quantity: QuantityDecimal
    ledger_sellable_quantity: Decimal
    ledger_quarantined_quantity: Decimal
    ledger_blocked_quantity: Decimal
    receipt_remaining_quantity: Decimal
    unlinked_sellable_adjustments: Decimal
    expected_receipt_remaining_quantity: Decimal
    ledger_entry_count: int
    is_consistent: bool
    discrepancies: list[ReconciliationDiscrepancyRead] = Field(default_factory=list)


class InventoryReconciliationReportRead(BaseModel):
    """Full inventory reconciliation report across all or selected batches (ADMIN / AUDITOR)."""

    generated_at: datetime
    business_date: date
    status: Literal["CONSISTENT", "DISCREPANCY_DETECTED"]
    total_batches_checked: int
    discrepancy_count: int
    total_receipt_value_remaining: MoneyDecimal
    batches: list[BatchReconciliationRead] = Field(default_factory=list)
    discrepancies: list[ReconciliationDiscrepancyRead] = Field(default_factory=list)


class InventoryReconciliationReportOperationalRead(BaseModel):
    """Operational reconciliation report omitting purchase cost totals (MANAGER)."""

    generated_at: datetime
    business_date: date
    status: Literal["CONSISTENT", "DISCREPANCY_DETECTED"]
    total_batches_checked: int
    discrepancy_count: int
    batches: list[BatchReconciliationOperationalRead] = Field(default_factory=list)
    discrepancies: list[ReconciliationDiscrepancyRead] = Field(default_factory=list)
