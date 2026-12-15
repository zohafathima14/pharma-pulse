"""Application service for authorized manual inventory adjustments and write-offs."""

from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    ConflictError,
    DomainValidationError,
    ResourceNotFoundError,
)
from app.core.idempotency import IdempotencyService, compute_request_hash
from app.core.permissions import ActorContext, Permission, require_permission
from app.db.session import transaction_scope
from app.domain.units import validate_quantity_for_unit
from app.models.batch import Batch
from app.models.enums import (
    AdjustmentType,
    InventoryBucket,
    LedgerTransactionType,
    PurchaseStatus,
)
from app.models.purchase import Purchase, PurchaseLine
from app.models.settings import PharmacySettings
from app.models.stock_adjustment import StockAdjustment
from app.repositories.batch_repository import BatchRepository
from app.repositories.medicine_repository import MedicineRepository
from app.repositories.stock_adjustment_repository import StockAdjustmentRepository
from app.schemas.stock_adjustment import StockAdjustmentCreate, StockAdjustmentRead
from app.services.audit_service import AuditService
from app.services.stock_ledger_service import StockLedgerService


def _adjustment_snapshot(adj: StockAdjustment) -> dict[str, Any]:
    return {
        "adjustment_reference": adj.adjustment_reference,
        "medicine_id": str(adj.medicine_id),
        "batch_id": str(adj.batch_id),
        "adjustment_type": adj.adjustment_type.value,
        "inventory_bucket": adj.inventory_bucket.value,
        "target_bucket": adj.target_bucket.value if adj.target_bucket else None,
        "quantity_change": str(adj.quantity_change),
        "previous_quantity": str(adj.previous_quantity),
        "new_quantity": str(adj.new_quantity),
        "unlinked_lot_quantity_delta": str(adj.unlinked_lot_quantity_delta),
    }


def _ledger_tx_type_for_adjustment(adj_type: AdjustmentType) -> LedgerTransactionType:
    if adj_type == AdjustmentType.DAMAGED:
        return LedgerTransactionType.DAMAGE
    if adj_type in {AdjustmentType.EXPIRED, AdjustmentType.MISSING}:
        return LedgerTransactionType.WRITE_OFF
    return LedgerTransactionType.ADJUSTMENT


def _audit_action_for_adjustment(adj_type: AdjustmentType) -> str:
    if adj_type == AdjustmentType.DAMAGED:
        return "DAMAGE"
    if adj_type in {AdjustmentType.EXPIRED, AdjustmentType.MISSING}:
        return "WRITE_OFF"
    return "STOCK_ADJUSTMENT"


class AdjustmentService:
    """Authorizes, executes, and logs manual stock adjustments with ledger synchronization."""

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.repo = StockAdjustmentRepository(db)
        self.medicine_repo = MedicineRepository(db)
        self.batch_repo = BatchRepository(db)
        self.ledger = StockLedgerService(db)
        self.audit = AuditService(db)
        self.idempotency = IdempotencyService(db)

    def _allow_fractional(self) -> bool:
        cfg = self.db.scalar(select(PharmacySettings).limit(1))
        return cfg.allow_fractional_quantities if cfg is not None else False

    def execute_idempotent(
        self,
        *,
        actor: ActorContext,
        endpoint: str,
        idempotency_key: str | None,
        payload_for_hash: Any,
        action_fn: Callable[[str | None, str | None], tuple[int, dict[str, Any]]],
    ) -> tuple[int, dict[str, Any]]:
        """Replay cached idempotent adjustment response or run inside transaction."""
        if idempotency_key is None or not idempotency_key.strip():
            return action_fn(None, None)

        clean_key = idempotency_key.strip()
        req_hash = compute_request_hash(payload_for_hash)
        cached = self.idempotency.lookup(
            actor_user_id=actor.user_id,
            endpoint=endpoint,
            idempotency_key=clean_key,
            request_hash=req_hash,
        )
        if cached is not None:
            return cached

        try:
            return action_fn(clean_key, req_hash)
        except IntegrityError:
            self.db.rollback()
            replayed = self.idempotency.lookup(
                actor_user_id=actor.user_id,
                endpoint=endpoint,
                idempotency_key=clean_key,
                request_hash=req_hash,
            )
            if replayed is not None:
                return replayed
            raise

    def _synchronize_sellable_receipt_lots(
        self,
        *,
        batch: Batch,
        quantity_change: Decimal,
        explicit_purchase_line_id: UUID | None,
    ) -> Decimal:
        """Keep PurchaseLine.remaining_quantity in sync with SELLABLE adjustments.

        Returns the net delta NOT absorbed by PurchaseLine receipt lots
        (``unlinked_lot_quantity_delta``).
        """
        current_unlinked_net = self.ledger.repo.get_unlinked_sellable_balance(batch.id)

        if explicit_purchase_line_id is not None:
            stmt = (
                select(PurchaseLine, Purchase)
                .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
                .where(
                    PurchaseLine.id == explicit_purchase_line_id,
                    PurchaseLine.batch_id == batch.id,
                )
            )
            row = self.db.execute(stmt).one_or_none()
            if row is None:
                raise DomainValidationError(
                    f"Purchase line '{explicit_purchase_line_id}' does not belong to "
                    f"batch '{batch.id}'."
                )
            pline, pur = row
            if pur.status != PurchaseStatus.RECEIVED:
                raise ConflictError("Referenced purchase line is not in RECEIVED status.")
            new_rem = pline.remaining_quantity + quantity_change
            if new_rem < Decimal("0"):
                raise DomainValidationError(
                    f"Adjustment would make purchase line '{pline.id}' "
                    "remaining_quantity negative.",
                    code="INSUFFICIENT_RECEIPT_QUANTITY",
                )
            if new_rem > pline.received_quantity:
                raise DomainValidationError(
                    f"Adjustment would exceed purchase line '{pline.id}' received_quantity "
                    f"({pline.received_quantity}).",
                    code="RECEIPT_OVERAGE_NOT_ALLOWED",
                )
            pline.remaining_quantity = new_rem
            return Decimal("0.000")

        is_postgres = self.db.get_bind().dialect.name == "postgresql"
        lot_stmt = (
            select(PurchaseLine)
            .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
            .where(
                PurchaseLine.batch_id == batch.id,
                Purchase.status == PurchaseStatus.RECEIVED,
            )
        )
        if quantity_change < Decimal("0"):
            # Negative SELLABLE adjustment: consume any unlinked surplus first, then FIFO lots
            reduce_total = -quantity_change
            from_unlinked = min(reduce_total, max(current_unlinked_net, Decimal("0.000")))
            remaining_from_lots = reduce_total - from_unlinked

            lots = list(
                self.db.scalars(
                    lot_stmt.where(PurchaseLine.remaining_quantity > 0).order_by(
                        Purchase.received_at.asc(),
                        PurchaseLine.created_at.asc(),
                        PurchaseLine.id.asc(),
                    )
                    if not is_postgres
                    else lot_stmt.where(PurchaseLine.remaining_quantity > 0)
                    .order_by(
                        Purchase.received_at.asc(),
                        PurchaseLine.created_at.asc(),
                        PurchaseLine.id.asc(),
                    )
                    .with_for_update(of=PurchaseLine)
                ).all()
            )
            for pline in lots:
                if remaining_from_lots <= Decimal("0"):
                    break
                take = min(remaining_from_lots, pline.remaining_quantity)
                pline.remaining_quantity = pline.remaining_quantity - take
                remaining_from_lots -= take

            if remaining_from_lots > Decimal("0"):
                raise DomainValidationError(
                    f"Negative sellable adjustment ({reduce_total}) exceeds available receipt "
                    f"and adjustment quantities on batch '{batch.batch_number}'.",
                    code="INSUFFICIENT_RECEIPT_QUANTITY",
                )

            return -from_unlinked

        # Positive SELLABLE adjustment: restore receipt headroom first (reverse FIFO),
        # track any surplus above received_quantity cleanly as unlinked_lot_quantity_delta.
        add_total = quantity_change
        lots = list(
            self.db.scalars(
                lot_stmt.where(
                    PurchaseLine.remaining_quantity < PurchaseLine.received_quantity
                ).order_by(
                    Purchase.received_at.desc(),
                    PurchaseLine.created_at.desc(),
                    PurchaseLine.id.desc(),
                )
            ).all()
        )
        remaining_to_restore = add_total
        for pline in lots:
            if remaining_to_restore <= Decimal("0"):
                break
            headroom = pline.received_quantity - pline.remaining_quantity
            if headroom <= Decimal("0"):
                continue
            restore = min(remaining_to_restore, headroom)
            pline.remaining_quantity = pline.remaining_quantity + restore
            remaining_to_restore -= restore

        return remaining_to_restore

    def create_adjustment(
        self,
        actor: ActorContext,
        data: StockAdjustmentCreate,
        *,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> StockAdjustment:
        """Execute an authorized inventory adjustment atomically with ledger and audit rows."""
        require_permission(actor, Permission.STOCK_ADJUST)

        with transaction_scope(self.db):
            allow_fractional = self._allow_fractional()

            if self.repo.get_by_reference(data.adjustment_reference) is not None:
                raise ConflictError(
                    f"Adjustment reference '{data.adjustment_reference}' already exists.",
                    code="DUPLICATE_ADJUSTMENT_REFERENCE",
                )

            medicine = self.medicine_repo.get_by_id(data.medicine_id)
            if medicine is None:
                raise ResourceNotFoundError("Medicine not found.")

            batch = self.batch_repo.get_by_id(data.batch_id, for_update=True)
            if batch is None:
                raise ResourceNotFoundError("Batch not found.")
            if batch.medicine_id != data.medicine_id:
                raise DomainValidationError(
                    "Batch does not belong to the specified medicine.",
                    code="BATCH_MEDICINE_MISMATCH",
                )

            abs_qty = abs(data.quantity_change)
            validate_quantity_for_unit(
                abs_qty,
                unit_of_measurement=medicine.unit_of_measurement,
                allow_fractional=allow_fractional,
            )

            if (
                data.inventory_bucket != InventoryBucket.SELLABLE
                and data.purchase_line_id is not None
            ):
                raise DomainValidationError(
                    "purchase_line_id is only applicable for SELLABLE bucket adjustments."
                )

            adj_id = uuid4()
            tx_type = _ledger_tx_type_for_adjustment(data.adjustment_type)
            reason_text = f"[{data.adjustment_type.value}] {data.reason}"
            if data.reference_note:
                reason_text = f"{reason_text} (Ref: {data.reference_note})"

            prev_qty, new_qty, target_prev, target_new = self.ledger.record_stock_adjustment(
                batch=batch,
                bucket=data.inventory_bucket,
                quantity_change=data.quantity_change,
                transaction_type=tx_type,
                adjustment_id=adj_id,
                actor=actor,
                reason=reason_text,
                target_bucket=data.target_bucket,
            )

            unlinked_delta = Decimal("0.000")
            if data.inventory_bucket == InventoryBucket.SELLABLE:
                unlinked_delta = self._synchronize_sellable_receipt_lots(
                    batch=batch,
                    quantity_change=data.quantity_change,
                    explicit_purchase_line_id=data.purchase_line_id,
                )

            adjustment = StockAdjustment(
                id=adj_id,
                adjustment_reference=data.adjustment_reference,
                medicine_id=data.medicine_id,
                batch_id=data.batch_id,
                purchase_line_id=data.purchase_line_id,
                adjustment_type=data.adjustment_type,
                source_classification=data.source_classification,
                inventory_bucket=data.inventory_bucket,
                target_bucket=data.target_bucket,
                quantity_change=data.quantity_change,
                quantity=abs_qty,
                previous_quantity=prev_qty,
                new_quantity=new_qty,
                target_previous_quantity=target_prev,
                target_new_quantity=target_new,
                unlinked_lot_quantity_delta=unlinked_delta,
                reason=data.reason,
                reference_note=data.reference_note,
                performed_by=actor.user_id,
            )
            self.repo.add(adjustment)

            self.audit.record_event(
                action=_audit_action_for_adjustment(data.adjustment_type),
                entity_type="stock_adjustment",
                entity_id=str(adjustment.id),
                actor_user_id=actor.user_id,
                actor_role=actor.role.value,
                after_data=_adjustment_snapshot(adjustment),
                reason=data.reason,
                request_id=actor.request_id,
                ip_address=actor.ip_address,
            )

            if idempotency_key and request_hash:
                body = StockAdjustmentRead.model_validate(adjustment).model_dump(mode="json")
                self.idempotency.store(
                    actor_user_id=actor.user_id,
                    endpoint="POST /api/v1/inventory/adjustments",
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    response_status=201,
                    response_body=body,
                )
        return adjustment

    def list_adjustments(
        self,
        actor: ActorContext,
        *,
        page: int = 1,
        page_size: int = 25,
        medicine_id: UUID | None = None,
        batch_id: UUID | None = None,
        adjustment_type: AdjustmentType | None = None,
        inventory_bucket: InventoryBucket | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        sort_by: str = "created_at",
        sort_dir: str = "desc",
    ) -> tuple[list[StockAdjustment], int]:
        """List authorized inventory adjustment history."""
        require_permission(actor, Permission.STOCK_READ)
        return self.repo.list_adjustments(
            page=page,
            page_size=page_size,
            medicine_id=medicine_id,
            batch_id=batch_id,
            adjustment_type=adjustment_type,
            inventory_bucket=inventory_bucket,
            date_from=date_from,
            date_to=date_to,
            sort_by=sort_by,
            sort_dir=sort_dir,
        )

    def get_adjustment(self, actor: ActorContext, adjustment_id: UUID) -> StockAdjustment:
        """Retrieve a single stock adjustment by ID."""
        require_permission(actor, Permission.STOCK_READ)
        adjustment = self.repo.get_by_id(adjustment_id)
        if adjustment is None:
            raise ResourceNotFoundError("Stock adjustment not found.")
        return adjustment
