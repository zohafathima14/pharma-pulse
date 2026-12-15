"""Domain enumerations shared across ORM models and Pydantic schemas."""

from enum import StrEnum


class UserRole(StrEnum):
    """Application authorization roles."""

    ADMIN = "ADMIN"
    MANAGER = "MANAGER"
    STAFF = "STAFF"
    AUDITOR = "AUDITOR"


class BatchStatus(StrEnum):
    """Operational lifecycle status of a batch (expiry is evaluated dynamically)."""

    ACTIVE = "ACTIVE"
    BLOCKED = "BLOCKED"
    CLOSED = "CLOSED"


class DiscountType(StrEnum):
    """Supported discount calculation modes."""

    NONE = "NONE"
    FLAT = "FLAT"
    PERCENTAGE = "PERCENTAGE"


class PurchaseStatus(StrEnum):
    """Lifecycle status of a purchase record."""

    DRAFT = "DRAFT"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"
    REVERSED = "REVERSED"


class SaleStatus(StrEnum):
    """Lifecycle status of a sale record."""

    DRAFT = "DRAFT"
    POSTED = "POSTED"
    CANCELLED = "CANCELLED"
    REVERSED = "REVERSED"


class InventoryBucket(StrEnum):
    """Independent physical stock buckets on a batch."""

    SELLABLE = "SELLABLE"
    QUARANTINED = "QUARANTINED"
    BLOCKED = "BLOCKED"


class LedgerTransactionType(StrEnum):
    """Immutable inventory ledger movement classifications."""

    PURCHASE_RECEIPT = "PURCHASE_RECEIPT"
    SALE = "SALE"
    SALE_REVERSAL = "SALE_REVERSAL"
    RETURN_TO_QUARANTINE = "RETURN_TO_QUARANTINE"
    RETURN_RESTOCK = "RETURN_RESTOCK"
    RETURN_DISPOSAL = "RETURN_DISPOSAL"
    SUPPLIER_RETURN = "SUPPLIER_RETURN"
    BATCH_BLOCK = "BATCH_BLOCK"
    BATCH_UNBLOCK = "BATCH_UNBLOCK"
    ADJUSTMENT = "ADJUSTMENT"
    DAMAGE = "DAMAGE"
    WRITE_OFF = "WRITE_OFF"


class LedgerReferenceType(StrEnum):
    """Originating document type for a stock ledger movement."""

    PURCHASE = "PURCHASE"
    SALE = "SALE"
    SALE_RETURN = "SALE_RETURN"
    SUPPLIER_RETURN = "SUPPLIER_RETURN"
    ADJUSTMENT = "ADJUSTMENT"
    BATCH_ACTION = "BATCH_ACTION"


class ReturnApprovalStatus(StrEnum):
    """Header-level inspection and approval state of a sale return."""

    PENDING_INSPECTION = "PENDING_INSPECTION"
    PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
    APPROVED_RESTOCK = "APPROVED_RESTOCK"
    APPROVED_DISPOSAL = "APPROVED_DISPOSAL"
    REJECTED = "REJECTED"


class ReturnCondition(StrEnum):
    """Observed physical condition of returned units."""

    SEALED_GOOD = "SEALED_GOOD"
    UNOPENED_INTACT = "UNOPENED_INTACT"
    OPENED = "OPENED"
    DAMAGED = "DAMAGED"
    EXPIRED = "EXPIRED"
    UNKNOWN = "UNKNOWN"
    OTHER = "OTHER"


class ReturnLineStatus(StrEnum):
    """Line-level inspection decision state."""

    PENDING_INSPECTION = "PENDING_INSPECTION"
    PARTIALLY_INSPECTED = "PARTIALLY_INSPECTED"
    APPROVED_RESTOCK = "APPROVED_RESTOCK"
    APPROVED_DAMAGED = "APPROVED_DAMAGED"
    APPROVED_DISPOSAL = "APPROVED_DISPOSAL"
    MIXED_INSPECTION = "MIXED_INSPECTION"


class ReturnInspectionClassification(StrEnum):
    """Quarantine inspection outcome classification."""

    QUARANTINED = "QUARANTINED"
    APPROVED_FOR_RESALE = "APPROVED_FOR_RESALE"
    DAMAGED = "DAMAGED"
    DISPOSED = "DISPOSED"


class SupplierReturnStatus(StrEnum):
    """Lifecycle status of a supplier purchase return."""

    POSTED = "POSTED"


class AdjustmentType(StrEnum):
    """Authorized manual inventory adjustment classifications."""

    DAMAGED = "DAMAGED"
    EXPIRED = "EXPIRED"
    MISSING = "MISSING"
    PHYSICAL_COUNT_DISCREPANCY = "PHYSICAL_COUNT_DISCREPANCY"
    INCORRECT_RECORD = "INCORRECT_RECORD"
    APPROVED_CORRECTION = "APPROVED_CORRECTION"


class AdjustmentSourceClassification(StrEnum):
    """Required source justification for inventory adjustments."""

    PHYSICAL_COUNT_SURPLUS = "PHYSICAL_COUNT_SURPLUS"
    DATA_ENTRY_CORRECTION = "DATA_ENTRY_CORRECTION"
    UNBILLED_BONUS = "UNBILLED_BONUS"
    DAMAGE_WRITE_OFF = "DAMAGE_WRITE_OFF"
    EXPIRY_WRITE_OFF = "EXPIRY_WRITE_OFF"
    SHRINKAGE_LOSS = "SHRINKAGE_LOSS"
    RECONCILIATION_REPAIR = "RECONCILIATION_REPAIR"
    OTHER = "OTHER"


class ExpiryCategory(StrEnum):
    """Dynamic batch expiry severity classification relative to business_date."""

    CRITICAL = "CRITICAL"
    URGENT = "URGENT"
    WARNING = "WARNING"
    UPCOMING = "UPCOMING"
    SAFE = "SAFE"


class StockHealthStatus(StrEnum):
    """Medicine-level stock availability classification based on eligible sellable stock."""

    OUT_OF_STOCK = "OUT_OF_STOCK"
    LOW_STOCK = "LOW_STOCK"
    ADEQUATE = "ADEQUATE"
