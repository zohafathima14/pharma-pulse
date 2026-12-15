"""Pydantic schemas for expiry monitoring, low-stock alerts, dashboard, valuation & movements."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.enums import (
    BatchStatus,
    ExpiryCategory,
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    StockHealthStatus,
)
from app.schemas.validators import (
    MoneyDecimal,
    PositiveQuantityDecimal,
    QuantityDecimal,
    SignedQuantityDecimal,
)


class ExpiryThresholdsRead(BaseModel):
    """Active expiry alert day cutoffs resolved from settings."""

    urgent_days: int
    warning_days: int
    upcoming_days: int


class ExpiryAlertItemRead(BaseModel):
    """Per-batch dynamic expiry classification preserving physical bucket separation."""

    batch_id: UUID
    batch_number: str
    medicine_id: UUID
    medicine_code: str
    medicine_name: str
    unit_of_measurement: str
    batch_status: BatchStatus
    expiry_date: date
    days_remaining: int
    expiry_category: ExpiryCategory
    is_expired: bool
    sellable_quantity: QuantityDecimal
    quarantined_quantity: QuantityDecimal
    blocked_quantity: QuantityDecimal
    total_physical_quantity: QuantityDecimal
    available_sellable_quantity: QuantityDecimal


class ExpiryCategoryCountsRead(BaseModel):
    """Batch counts across each expiry classification (physical stock > 0)."""

    expired_with_stock_count: int
    urgent_count: int
    warning_count: int
    upcoming_count: int
    safe_count: int
    zero_stock_expired_count: int


class ExpiryReportResponse(BaseModel):
    """Read-only expiry monitoring report separating expired stock from actionable alerts."""

    business_date: date
    thresholds: ExpiryThresholdsRead
    counts: ExpiryCategoryCountsRead
    expired_stock: list[ExpiryAlertItemRead] = Field(default_factory=list)
    items: list[ExpiryAlertItemRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int


class LowStockMedicineItemRead(BaseModel):
    """Medicine-level sellable availability vs reorder_level."""

    medicine_id: UUID
    medicine_code: str
    medicine_name: str
    category: str | None
    unit_of_measurement: str
    is_active: bool
    reorder_level: QuantityDecimal
    target_stock: QuantityDecimal | None
    available_sellable_quantity: QuantityDecimal
    quarantined_quantity: QuantityDecimal
    blocked_quantity: QuantityDecimal
    expired_sellable_quantity: QuantityDecimal
    active_sellable_batch_count: int
    stock_status: StockHealthStatus
    shortage_quantity: QuantityDecimal
    suggested_reorder_quantity: QuantityDecimal | None


class LowStockReportResponse(BaseModel):
    """Paginated medicine-level low-stock and out-of-stock monitoring report."""

    business_date: date
    out_of_stock_count: int
    low_stock_count: int
    adequate_count: int
    items: list[LowStockMedicineItemRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int


class DashboardSummaryRead(BaseModel):
    """Read-only executive operational summary keeping batch, medicine & unit totals distinct."""

    business_date: date
    thresholds: ExpiryThresholdsRead
    total_active_medicines: int
    total_active_batches: int
    total_sellable_units: QuantityDecimal
    total_quarantined_units: QuantityDecimal
    total_blocked_units: QuantityDecimal
    expired_sellable_units: QuantityDecimal
    expired_batch_count: int
    expiring_soon_batch_count: int
    low_stock_medicine_count: int
    out_of_stock_medicine_count: int


class ValuationReceiptLotRead(BaseModel):
    """Remaining receipt-lot contribution to sellable batch valuation."""

    purchase_id: UUID
    purchase_reference: str
    purchase_line_id: UUID
    received_at: datetime | None
    remaining_quantity: QuantityDecimal
    unit_cost: MoneyDecimal
    line_value: MoneyDecimal


class BucketValuationSummaryRead(BaseModel):
    """Aggregate valuation across SELLABLE, QUARANTINED, and BLOCKED stock buckets."""

    sellable_valued_quantity: QuantityDecimal
    sellable_receipt_value: MoneyDecimal
    unvalued_sellable_quantity: QuantityDecimal
    quarantined_valued_quantity: QuantityDecimal
    quarantined_provenance_value: MoneyDecimal
    unvalued_quarantined_quantity: QuantityDecimal
    blocked_valued_quantity: QuantityDecimal
    blocked_provenance_value: MoneyDecimal
    unvalued_blocked_quantity: QuantityDecimal
    total_valued_quantity: QuantityDecimal
    total_provenance_value: MoneyDecimal
    total_unvalued_quantity: QuantityDecimal


class BatchValuationItemRead(BaseModel):
    """Per-batch valuation separating provenanced values from unlinked/unvalued quantities."""

    batch_id: UUID
    batch_number: str
    medicine_id: UUID
    medicine_code: str
    medicine_name: str
    expiry_date: date
    is_expired: bool
    sellable_quantity: QuantityDecimal
    sellable_valued_quantity: QuantityDecimal
    sellable_receipt_value: MoneyDecimal
    unvalued_sellable_quantity: QuantityDecimal
    quarantined_quantity: QuantityDecimal
    quarantined_valued_quantity: QuantityDecimal
    quarantined_provenance_value: MoneyDecimal
    unvalued_quarantined_quantity: QuantityDecimal
    blocked_quantity: QuantityDecimal
    blocked_valued_quantity: QuantityDecimal
    blocked_provenance_value: MoneyDecimal
    unvalued_blocked_quantity: QuantityDecimal
    total_provenance_value: MoneyDecimal
    receipt_lots: list[ValuationReceiptLotRead] = Field(default_factory=list)


class InventoryValuationReportRead(BaseModel):
    """Operational receipt-cost valuation report (ADMIN / MANAGER / AUDITOR)."""

    generated_at: datetime
    business_date: date
    valuation_basis: str
    valuation_disclaimer: str
    limitations: list[str]
    totals: BucketValuationSummaryRead
    items: list[BatchValuationItemRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int


class StockMovementItemRead(BaseModel):
    """Read-only enriched StockLedger movement entry with source/destination buckets."""

    ledger_id: UUID
    timestamp: datetime
    medicine_id: UUID
    medicine_code: str
    medicine_name: str
    batch_id: UUID
    batch_number: str
    movement_type: LedgerTransactionType
    inventory_bucket: InventoryBucket
    source_bucket: InventoryBucket | None
    destination_bucket: InventoryBucket | None
    quantity_change: SignedQuantityDecimal
    quantity: PositiveQuantityDecimal
    balance_after: Decimal | None
    reference_type: LedgerReferenceType
    reference_id: UUID
    reference_document: str | None
    actor_user_id: UUID | None
    actor_username: str | None
    reason: str | None


class StockMovementReportResponse(BaseModel):
    """Paginated read-only StockLedger movement report."""

    items: list[StockMovementItemRead] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
    total_pages: int
