"""Pydantic read schema for immutable stock ledger movements."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.enums import InventoryBucket, LedgerReferenceType, LedgerTransactionType
from app.schemas.validators import QuantityDecimal, SignedQuantityDecimal


class StockLedgerRead(BaseModel):
    """Read-only representation of an immutable stock ledger transaction."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    medicine_id: UUID
    batch_id: UUID
    transaction_type: LedgerTransactionType
    inventory_bucket: InventoryBucket
    quantity_change: SignedQuantityDecimal
    bucket_balance_after: QuantityDecimal | None
    reference_type: LedgerReferenceType
    reference_id: UUID
    performed_by: UUID | None
    reason: str | None
    created_at: datetime
