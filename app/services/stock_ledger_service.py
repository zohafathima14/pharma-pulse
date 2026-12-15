"""Centralized service for atomic batch bucket updates and immutable ledger entries."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError
from app.core.permissions import ActorContext
from app.models.batch import Batch
from app.models.enums import InventoryBucket, LedgerReferenceType, LedgerTransactionType
from app.models.stock_ledger import StockLedger
from app.repositories.stock_ledger_repository import StockLedgerRepository


class StockLedgerService:
    """Single authoritative mutator of batch stock buckets and StockLedger rows."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = StockLedgerRepository(db)

    def record_purchase_receipt(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        purchase_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Increase sellable stock on batch and append immutable PURCHASE_RECEIPT ledger row."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Receipt quantity must be greater than zero.")

        batch.sellable_quantity = batch.sellable_quantity + quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.PURCHASE_RECEIPT,
            inventory_bucket=InventoryBucket.SELLABLE,
            quantity_change=quantity,
            bucket_balance_after=batch.sellable_quantity,
            reference_type=LedgerReferenceType.PURCHASE,
            reference_id=purchase_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    def record_sale_deduction(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Deduct sellable stock on batch and append immutable SALE ledger row."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Sale deduction quantity must be greater than zero.")
        if batch.sellable_quantity < quantity:
            raise DomainValidationError(
                f"Insufficient sellable stock on batch '{batch.batch_number}'.",
                code="INSUFFICIENT_STOCK",
            )

        batch.sellable_quantity = batch.sellable_quantity - quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.SALE,
            inventory_bucket=InventoryBucket.SELLABLE,
            quantity_change=-quantity,
            bucket_balance_after=batch.sellable_quantity,
            reference_type=LedgerReferenceType.SALE,
            reference_id=sale_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    def record_sale_reversal(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Restore sellable stock on batch and append immutable SALE_REVERSAL ledger row."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Reversal quantity must be greater than zero.")

        batch.sellable_quantity = batch.sellable_quantity + quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.SALE_REVERSAL,
            inventory_bucket=InventoryBucket.SELLABLE,
            quantity_change=quantity,
            bucket_balance_after=batch.sellable_quantity,
            reference_type=LedgerReferenceType.SALE,
            reference_id=sale_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    @staticmethod
    def _get_bucket_qty(batch: Batch, bucket: InventoryBucket) -> Decimal:
        if bucket == InventoryBucket.SELLABLE:
            return batch.sellable_quantity
        if bucket == InventoryBucket.QUARANTINED:
            return batch.quarantined_quantity
        return batch.blocked_quantity

    @staticmethod
    def _set_bucket_qty(batch: Batch, bucket: InventoryBucket, value: Decimal) -> None:
        if value < Decimal("0"):
            raise DomainValidationError(
                f"Inventory bucket '{bucket.value}' on batch '{batch.batch_number}' "
                "cannot become negative.",
                code="INSUFFICIENT_STOCK",
            )
        if bucket == InventoryBucket.SELLABLE:
            batch.sellable_quantity = value
        elif bucket == InventoryBucket.QUARANTINED:
            batch.quarantined_quantity = value
        else:
            batch.blocked_quantity = value

    def record_return_to_quarantine(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_return_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Move customer-returned units into QUARANTINED and record RETURN_TO_QUARANTINE."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Returned quantity must be greater than zero.")

        batch.quarantined_quantity = batch.quarantined_quantity + quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.RETURN_TO_QUARANTINE,
            inventory_bucket=InventoryBucket.QUARANTINED,
            quantity_change=quantity,
            bucket_balance_after=batch.quarantined_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    def record_return_restock(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_return_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> tuple[StockLedger, StockLedger]:
        """Release inspected units from QUARANTINED back to SELLABLE."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Restock quantity must be greater than zero.")
        if batch.quarantined_quantity < quantity:
            raise DomainValidationError(
                f"Insufficient quarantined stock on batch '{batch.batch_number}'.",
                code="INSUFFICIENT_QUARANTINE_STOCK",
            )

        batch.quarantined_quantity = batch.quarantined_quantity - quantity
        out_entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.RETURN_RESTOCK,
            inventory_bucket=InventoryBucket.QUARANTINED,
            quantity_change=-quantity,
            bucket_balance_after=batch.quarantined_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        self.repo.append(out_entry)

        batch.sellable_quantity = batch.sellable_quantity + quantity
        in_entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.RETURN_RESTOCK,
            inventory_bucket=InventoryBucket.SELLABLE,
            quantity_change=quantity,
            bucket_balance_after=batch.sellable_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        self.repo.append(in_entry)
        return out_entry, in_entry

    def record_return_damaged(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_return_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> tuple[StockLedger, StockLedger]:
        """Move inspected damaged units from QUARANTINED into BLOCKED."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Damaged quantity must be greater than zero.")
        if batch.quarantined_quantity < quantity:
            raise DomainValidationError(
                f"Insufficient quarantined stock on batch '{batch.batch_number}'.",
                code="INSUFFICIENT_QUARANTINE_STOCK",
            )

        batch.quarantined_quantity = batch.quarantined_quantity - quantity
        out_entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.DAMAGE,
            inventory_bucket=InventoryBucket.QUARANTINED,
            quantity_change=-quantity,
            bucket_balance_after=batch.quarantined_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        self.repo.append(out_entry)

        batch.blocked_quantity = batch.blocked_quantity + quantity
        in_entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.DAMAGE,
            inventory_bucket=InventoryBucket.BLOCKED,
            quantity_change=quantity,
            bucket_balance_after=batch.blocked_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        self.repo.append(in_entry)
        return out_entry, in_entry

    def record_return_disposal(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        sale_return_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Deduct disposed returned stock permanently from QUARANTINED."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Disposal quantity must be greater than zero.")
        if batch.quarantined_quantity < quantity:
            raise DomainValidationError(
                f"Insufficient quarantined stock on batch '{batch.batch_number}'.",
                code="INSUFFICIENT_QUARANTINE_STOCK",
            )

        batch.quarantined_quantity = batch.quarantined_quantity - quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.RETURN_DISPOSAL,
            inventory_bucket=InventoryBucket.QUARANTINED,
            quantity_change=-quantity,
            bucket_balance_after=batch.quarantined_quantity,
            reference_type=LedgerReferenceType.SALE_RETURN,
            reference_id=sale_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    def record_supplier_return(
        self,
        *,
        batch: Batch,
        quantity: Decimal,
        supplier_return_id: UUID,
        actor: ActorContext,
        reason: str,
    ) -> StockLedger:
        """Deduct unconsumed sellable stock returned to a supplier."""
        if quantity <= Decimal("0"):
            raise DomainValidationError("Supplier return quantity must be greater than zero.")
        if batch.sellable_quantity < quantity:
            raise DomainValidationError(
                f"Insufficient sellable stock on batch '{batch.batch_number}'.",
                code="INSUFFICIENT_STOCK",
            )

        batch.sellable_quantity = batch.sellable_quantity - quantity
        entry = StockLedger(
            medicine_id=batch.medicine_id,
            batch_id=batch.id,
            transaction_type=LedgerTransactionType.SUPPLIER_RETURN,
            inventory_bucket=InventoryBucket.SELLABLE,
            quantity_change=-quantity,
            bucket_balance_after=batch.sellable_quantity,
            reference_type=LedgerReferenceType.SUPPLIER_RETURN,
            reference_id=supplier_return_id,
            performed_by=actor.user_id,
            reason=reason,
        )
        return self.repo.append(entry)

    def record_stock_adjustment(
        self,
        *,
        batch: Batch,
        bucket: InventoryBucket,
        quantity_change: Decimal,
        transaction_type: LedgerTransactionType,
        adjustment_id: UUID,
        actor: ActorContext,
        reason: str,
        target_bucket: InventoryBucket | None = None,
    ) -> tuple[Decimal, Decimal, Decimal | None, Decimal | None]:
        """Apply an authorized bucket adjustment (or bucket transfer) with ledger entries."""
        if quantity_change == Decimal("0"):
            raise DomainValidationError("Adjustment quantity_change must be non-zero.")

        prev_qty = self._get_bucket_qty(batch, bucket)
        if target_bucket is not None:
            if target_bucket == bucket:
                raise DomainValidationError("target_bucket must differ from inventory_bucket.")
            if quantity_change >= Decimal("0"):
                raise DomainValidationError(
                    "Bucket-transfer adjustments must use a negative source quantity_change."
                )
            move_qty = -quantity_change
            new_qty = prev_qty - move_qty
            self._set_bucket_qty(batch, bucket, new_qty)
            self.repo.append(
                StockLedger(
                    medicine_id=batch.medicine_id,
                    batch_id=batch.id,
                    transaction_type=transaction_type,
                    inventory_bucket=bucket,
                    quantity_change=-move_qty,
                    bucket_balance_after=new_qty,
                    reference_type=LedgerReferenceType.ADJUSTMENT,
                    reference_id=adjustment_id,
                    performed_by=actor.user_id,
                    reason=reason,
                )
            )
            target_prev = self._get_bucket_qty(batch, target_bucket)
            target_new = target_prev + move_qty
            self._set_bucket_qty(batch, target_bucket, target_new)
            self.repo.append(
                StockLedger(
                    medicine_id=batch.medicine_id,
                    batch_id=batch.id,
                    transaction_type=transaction_type,
                    inventory_bucket=target_bucket,
                    quantity_change=move_qty,
                    bucket_balance_after=target_new,
                    reference_type=LedgerReferenceType.ADJUSTMENT,
                    reference_id=adjustment_id,
                    performed_by=actor.user_id,
                    reason=reason,
                )
            )
            return prev_qty, new_qty, target_prev, target_new

        new_qty = prev_qty + quantity_change
        self._set_bucket_qty(batch, bucket, new_qty)
        self.repo.append(
            StockLedger(
                medicine_id=batch.medicine_id,
                batch_id=batch.id,
                transaction_type=transaction_type,
                inventory_bucket=bucket,
                quantity_change=quantity_change,
                bucket_balance_after=new_qty,
                reference_type=LedgerReferenceType.ADJUSTMENT,
                reference_id=adjustment_id,
                performed_by=actor.user_id,
                reason=reason,
            )
        )
        return prev_qty, new_qty, None, None
