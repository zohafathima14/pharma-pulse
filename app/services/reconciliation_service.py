"""Read-only inventory reconciliation service comparing batches, receipts, and ledger."""

from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.core.permissions import ActorContext, Permission, require_permission
from app.db.session import transaction_scope
from app.domain.expiry import get_business_date
from app.domain.pricing import quantize_money
from app.models.batch import Batch
from app.models.enums import (
    InventoryBucket,
    LedgerReferenceType,
    LedgerTransactionType,
    PurchaseStatus,
    SaleStatus,
)
from app.models.purchase import Purchase, PurchaseLine
from app.models.sale import Sale, SaleAllocation, SaleLine
from app.models.sale_return import SaleReturn, SaleReturnLine
from app.models.settings import PharmacySettings
from app.models.stock_adjustment import StockAdjustment
from app.models.supplier_return import SupplierReturn, SupplierReturnLine
from app.repositories.stock_ledger_repository import StockLedgerRepository
from app.schemas.reconciliation import (
    BatchReconciliationRead,
    InventoryReconciliationReportRead,
    ReconciliationDiscrepancyRead,
)
from app.services.audit_service import AuditService


class ReconciliationService:
    """Performs strictly read-only integrity checks without auto-repairing balances."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.ledger_repo = StockLedgerRepository(db)
        self.audit = AuditService(db)

    def _business_date(self):
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        tz = cfg.timezone if cfg is not None else self.settings.default_pharmacy_timezone
        return get_business_date(tz)

    def _reconcile_single_batch(
        self, batch: Batch
    ) -> tuple[BatchReconciliationRead, list[ReconciliationDiscrepancyRead]]:
        discrepancies: list[ReconciliationDiscrepancyRead] = []

        # 1. Negative batch bucket checks
        for bucket_name, val in (
            ("sellable_quantity", batch.sellable_quantity),
            ("quarantined_quantity", batch.quarantined_quantity),
            ("blocked_quantity", batch.blocked_quantity),
        ):
            if val < Decimal("0"):
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="NEGATIVE_BATCH_BALANCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        message=f"Batch bucket '{bucket_name}' is negative.",
                        expected_value=">= 0.000",
                        actual_value=str(val),
                    )
                )

        # 2. Ledger-derived bucket sums vs stored batch buckets
        ledger_sellable = self.ledger_repo.sum_bucket_balance(batch.id, InventoryBucket.SELLABLE)
        ledger_quarantined = self.ledger_repo.sum_bucket_balance(
            batch.id, InventoryBucket.QUARANTINED
        )
        ledger_blocked = self.ledger_repo.sum_bucket_balance(batch.id, InventoryBucket.BLOCKED)

        for code, label, stored, ledger_sum in (
            (
                "LEDGER_SELLABLE_MISMATCH",
                "SELLABLE",
                batch.sellable_quantity,
                ledger_sellable,
            ),
            (
                "LEDGER_QUARANTINED_MISMATCH",
                "QUARANTINED",
                batch.quarantined_quantity,
                ledger_quarantined,
            ),
            (
                "LEDGER_BLOCKED_MISMATCH",
                "BLOCKED",
                batch.blocked_quantity,
                ledger_blocked,
            ),
        ):
            if stored != ledger_sum:
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code=code,
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        message=(
                            f"Stored {label} balance ({stored}) differs from "
                            f"StockLedger sum ({ledger_sum})."
                        ),
                        expected_value=str(ledger_sum),
                        actual_value=str(stored),
                    )
                )

        # 3. Receipt-level remaining_quantity integrity & batch reconciliation
        pl_rows = self.db.execute(
            select(PurchaseLine, Purchase)
            .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
            .where(PurchaseLine.batch_id == batch.id)
        ).all()

        eligible_receipt_remaining = Decimal("0.000")
        receipt_value_remaining = Decimal("0.0000")

        for pline, purchase in pl_rows:
            if pline.remaining_quantity < Decimal("0"):
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="NEGATIVE_RECEIPT_BALANCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        purchase_line_id=pline.id,
                        message=f"Purchase line '{pline.id}' has negative remaining_quantity.",
                        expected_value=">= 0.000",
                        actual_value=str(pline.remaining_quantity),
                    )
                )
            if pline.remaining_quantity > pline.received_quantity:
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="RECEIPT_EXCEEDS_RECEIVED",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        purchase_line_id=pline.id,
                        message=(
                            f"Purchase line '{pline.id}' remaining_quantity "
                            f"({pline.remaining_quantity}) exceeds "
                            f"received_quantity ({pline.received_quantity})."
                        ),
                        expected_value=f"<= {pline.received_quantity}",
                        actual_value=str(pline.remaining_quantity),
                    )
                )
            if purchase.status == PurchaseStatus.RECEIVED:
                eligible_receipt_remaining += pline.remaining_quantity
                receipt_value_remaining += quantize_money(
                    pline.remaining_quantity * pline.unit_cost
                )
            elif pline.remaining_quantity != Decimal("0"):
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="NON_RECEIVED_RECEIPT_HAS_BALANCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        purchase_line_id=pline.id,
                        message=(
                            f"Non-RECEIVED purchase '{purchase.purchase_reference}' carries "
                            f"remaining_quantity {pline.remaining_quantity}."
                        ),
                        expected_value="0.000",
                        actual_value=str(pline.remaining_quantity),
                    )
                )

        unlinked_adj = self.ledger_repo.get_unlinked_sellable_balance(batch.id)
        expected_receipt_remaining = batch.sellable_quantity - unlinked_adj
        if eligible_receipt_remaining != expected_receipt_remaining:
            discrepancies.append(
                ReconciliationDiscrepancyRead(
                    code="RECEIPT_BATCH_MISMATCH",
                    severity="CRITICAL",
                    batch_id=batch.id,
                    batch_number=batch.batch_number,
                    medicine_id=batch.medicine_id,
                    message=(
                        f"Eligible receipt remaining quantity ({eligible_receipt_remaining}) "
                        f"differs from expected receipt balance ({expected_receipt_remaining})."
                    ),
                    expected_value=str(expected_receipt_remaining),
                    actual_value=str(eligible_receipt_remaining),
                )
            )

        # 4. Chronological movement sequence & document reference verification
        entries = self.ledger_repo.list_for_batch(batch.id)
        running: dict[InventoryBucket, Decimal] = {
            InventoryBucket.SELLABLE: Decimal("0.000"),
            InventoryBucket.QUARANTINED: Decimal("0.000"),
            InventoryBucket.BLOCKED: Decimal("0.000"),
        }
        grouped_doc_totals: dict[
            tuple[LedgerReferenceType, UUID, LedgerTransactionType, InventoryBucket],
            Decimal,
        ] = defaultdict(lambda: Decimal("0.000"))

        for entry in entries:
            running[entry.inventory_bucket] += entry.quantity_change
            curr_bal = running[entry.inventory_bucket]
            if curr_bal < Decimal("0"):
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="INVALID_MOVEMENT_SEQUENCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        reference_type=entry.reference_type.value,
                        reference_id=entry.reference_id,
                        message=(
                            f"Running {entry.inventory_bucket.value} balance dropped below zero "
                            f"at ledger entry '{entry.id}' ({curr_bal})."
                        ),
                        expected_value=">= 0.000",
                        actual_value=str(curr_bal),
                    )
                )
            if entry.bucket_balance_after is not None and entry.bucket_balance_after != curr_bal:
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="INVALID_MOVEMENT_SEQUENCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        reference_type=entry.reference_type.value,
                        reference_id=entry.reference_id,
                        message=(
                            f"Ledger entry '{entry.id}' recorded bucket_balance_after="
                            f"{entry.bucket_balance_after}, vs running sum {curr_bal}."
                        ),
                        expected_value=str(curr_bal),
                        actual_value=str(entry.bucket_balance_after),
                    )
                )

            grouped_doc_totals[
                (
                    entry.reference_type,
                    entry.reference_id,
                    entry.transaction_type,
                    entry.inventory_bucket,
                )
            ] += entry.quantity_change

        for (ref_type, ref_id, tx_type, bucket), ledger_net in grouped_doc_totals.items():
            expected_doc_qty = self._expected_document_quantity(
                batch_id=batch.id,
                ref_type=ref_type,
                ref_id=ref_id,
                tx_type=tx_type,
                bucket=bucket,
            )
            if expected_doc_qty is None:
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="MISSING_LEDGER_REFERENCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        reference_type=ref_type.value,
                        reference_id=ref_id,
                        message=(
                            f"StockLedger references missing {ref_type.value} document '{ref_id}'."
                        ),
                        expected_value="Valid document",
                        actual_value="Missing",
                    )
                )
            elif ledger_net != expected_doc_qty:
                discrepancies.append(
                    ReconciliationDiscrepancyRead(
                        code="DUPLICATE_OR_MISMATCHED_LEDGER_REFERENCE",
                        severity="CRITICAL",
                        batch_id=batch.id,
                        batch_number=batch.batch_number,
                        medicine_id=batch.medicine_id,
                        reference_type=ref_type.value,
                        reference_id=ref_id,
                        message=(
                            f"Ledger total ({ledger_net}) for {ref_type.value} '{ref_id}' "
                            f"({tx_type.value}/{bucket.value}) differs from document quantity "
                            f"({expected_doc_qty})."
                        ),
                        expected_value=str(expected_doc_qty),
                        actual_value=str(ledger_net),
                    )
                )

        batch_report = BatchReconciliationRead(
            batch_id=batch.id,
            medicine_id=batch.medicine_id,
            batch_number=batch.batch_number,
            stored_sellable_quantity=batch.sellable_quantity,
            stored_quarantined_quantity=batch.quarantined_quantity,
            stored_blocked_quantity=batch.blocked_quantity,
            ledger_sellable_quantity=ledger_sellable,
            ledger_quarantined_quantity=ledger_quarantined,
            ledger_blocked_quantity=ledger_blocked,
            receipt_remaining_quantity=eligible_receipt_remaining,
            unlinked_sellable_adjustments=unlinked_adj,
            expected_receipt_remaining_quantity=expected_receipt_remaining,
            receipt_value_remaining=quantize_money(receipt_value_remaining),
            ledger_entry_count=len(entries),
            is_consistent=len(discrepancies) == 0,
            discrepancies=discrepancies,
        )
        return batch_report, discrepancies

    def _expected_document_quantity(
        self,
        *,
        batch_id: UUID,
        ref_type: LedgerReferenceType,
        ref_id: UUID,
        tx_type: LedgerTransactionType,
        bucket: InventoryBucket,
    ) -> Decimal | None:
        """Compute expected signed ledger delta for a originating document, or None if missing."""
        if ref_type == LedgerReferenceType.PURCHASE:
            purchase = self.db.get(Purchase, ref_id)
            if purchase is None:
                return None
            if tx_type == LedgerTransactionType.PURCHASE_RECEIPT:
                total = self.db.scalar(
                    select(func.coalesce(func.sum(PurchaseLine.received_quantity), 0)).where(
                        PurchaseLine.purchase_id == ref_id,
                        PurchaseLine.batch_id == batch_id,
                    )
                )
                return Decimal(str(total or 0))
            return Decimal("0.000")

        if ref_type == LedgerReferenceType.SALE:
            sale = self.db.get(Sale, ref_id)
            if sale is None:
                return None
            allocated = Decimal(
                str(
                    self.db.scalar(
                        select(func.coalesce(func.sum(SaleAllocation.allocated_quantity), 0))
                        .join(SaleLine, SaleAllocation.sale_line_id == SaleLine.id)
                        .where(
                            SaleLine.sale_id == ref_id,
                            SaleAllocation.batch_id == batch_id,
                        )
                    )
                    or 0
                )
            )
            if tx_type == LedgerTransactionType.SALE:
                return -allocated
            if tx_type == LedgerTransactionType.SALE_REVERSAL:
                return allocated if sale.status == SaleStatus.REVERSED else Decimal("0.000")
            return Decimal("0.000")

        if ref_type == LedgerReferenceType.SALE_RETURN:
            sale_return = self.db.get(SaleReturn, ref_id)
            if sale_return is None:
                return None
            row = self.db.execute(
                select(
                    func.coalesce(func.sum(SaleReturnLine.returned_quantity), 0),
                    func.coalesce(func.sum(SaleReturnLine.approved_quantity), 0),
                    func.coalesce(func.sum(SaleReturnLine.damaged_quantity), 0),
                    func.coalesce(func.sum(SaleReturnLine.disposed_quantity), 0),
                ).where(
                    SaleReturnLine.sale_return_id == ref_id,
                    SaleReturnLine.batch_id == batch_id,
                )
            ).one()
            ret_qty = Decimal(str(row[0] or 0))
            app_qty = Decimal(str(row[1] or 0))
            dmg_qty = Decimal(str(row[2] or 0))
            disp_qty = Decimal(str(row[3] or 0))

            if tx_type == LedgerTransactionType.RETURN_TO_QUARANTINE:
                return ret_qty if bucket == InventoryBucket.QUARANTINED else Decimal("0.000")
            if tx_type == LedgerTransactionType.RETURN_RESTOCK:
                if bucket == InventoryBucket.QUARANTINED:
                    return -app_qty
                if bucket == InventoryBucket.SELLABLE:
                    return app_qty
                return Decimal("0.000")
            if tx_type == LedgerTransactionType.DAMAGE:
                if bucket == InventoryBucket.QUARANTINED:
                    return -dmg_qty
                if bucket == InventoryBucket.BLOCKED:
                    return dmg_qty
                return Decimal("0.000")
            if tx_type == LedgerTransactionType.RETURN_DISPOSAL:
                return -disp_qty if bucket == InventoryBucket.QUARANTINED else Decimal("0.000")
            return Decimal("0.000")

        if ref_type == LedgerReferenceType.SUPPLIER_RETURN:
            sup_ret = self.db.get(SupplierReturn, ref_id)
            if sup_ret is None:
                return None
            qty = Decimal(
                str(
                    self.db.scalar(
                        select(
                            func.coalesce(func.sum(SupplierReturnLine.returned_quantity), 0)
                        ).where(
                            SupplierReturnLine.supplier_return_id == ref_id,
                            SupplierReturnLine.batch_id == batch_id,
                        )
                    )
                    or 0
                )
            )
            return -qty if bucket == InventoryBucket.SELLABLE else Decimal("0.000")

        if ref_type == LedgerReferenceType.ADJUSTMENT:
            adj = self.db.get(StockAdjustment, ref_id)
            if adj is None or adj.batch_id != batch_id:
                return None
            if bucket == adj.inventory_bucket:
                return adj.quantity_change
            if adj.target_bucket == bucket:
                return -adj.quantity_change
            return Decimal("0.000")

        if ref_type == LedgerReferenceType.BATCH_ACTION:
            batch = self.db.get(Batch, ref_id)
            if batch is None or batch.id != batch_id:
                return None
            return Decimal("0.000")

        return None

    def run_reconciliation(
        self,
        actor: ActorContext,
        *,
        batch_id: UUID | None = None,
    ) -> InventoryReconciliationReportRead:
        """Compare batches, receipts, and StockLedger without modifying inventory."""
        require_permission(actor, Permission.RECONCILIATION_RUN)
        business_date = self._business_date()
        now = datetime.now(UTC)

        if batch_id is not None:
            batch = self.db.get(Batch, batch_id)
            if batch is None:
                raise ResourceNotFoundError("Batch not found.")
            batches = [batch]
        else:
            batches = list(
                self.db.scalars(
                    select(Batch).order_by(Batch.created_at.asc(), Batch.id.asc())
                ).all()
            )

        batch_reports: list[BatchReconciliationRead] = []
        all_discrepancies: list[ReconciliationDiscrepancyRead] = []
        total_value = Decimal("0.0000")

        for batch in batches:
            b_report, b_discs = self._reconcile_single_batch(batch)
            batch_reports.append(b_report)
            all_discrepancies.extend(b_discs)
            total_value += b_report.receipt_value_remaining

        report = InventoryReconciliationReportRead(
            generated_at=now,
            business_date=business_date,
            status="CONSISTENT" if not all_discrepancies else "DISCREPANCY_DETECTED",
            total_batches_checked=len(batches),
            discrepancy_count=len(all_discrepancies),
            total_receipt_value_remaining=quantize_money(total_value),
            batches=batch_reports,
            discrepancies=all_discrepancies,
        )

        # Record read-only reconciliation audit event without touching inventory
        action = "RECONCILIATION_MISMATCH" if all_discrepancies else "RECONCILIATION_CHECKED"
        with transaction_scope(self.db):
            self.audit.record_event(
                action=action,
                entity_type="inventory_reconciliation",
                entity_id=str(batch_id) if batch_id else "ALL",
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data={
                    "status": report.status,
                    "total_batches_checked": report.total_batches_checked,
                    "discrepancy_count": report.discrepancy_count,
                },
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )

        return report
