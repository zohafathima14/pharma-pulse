"""Pure deterministic FEFO (across batches) + FIFO (within batch receipt lots) allocator."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import ConflictError, DomainValidationError
from app.domain.expiry import is_batch_expired
from app.domain.pricing import quantize_money
from app.models.enums import BatchStatus


@dataclass(frozen=True, slots=True)
class ReceiptLotCandidate:
    """Unconsumed purchase receipt lot within a batch for intra-batch FIFO COGS."""

    purchase_line_id: UUID
    remaining_quantity: Decimal
    unit_cost: Decimal
    received_at: datetime
    created_at: datetime


@dataclass(frozen=True, slots=True)
class BatchCandidate:
    """Batch candidate snapshot evaluated for FEFO eligibility."""

    batch_id: UUID
    batch_number: str
    expiry_date: date
    received_date: date
    status: BatchStatus
    sellable_quantity: Decimal
    lots: tuple[ReceiptLotCandidate, ...]
    unlinked_sellable_quantity: Decimal = Decimal("0.000")


@dataclass(frozen=True, slots=True)
class AllocatedLotSlice:
    """Resulting batch + receipt-lot allocation slice with exact unit cost and COGS."""

    batch_id: UUID
    batch_number: str
    expiry_date: date
    purchase_line_id: UUID | None
    allocated_quantity: Decimal
    unit_cost: Decimal
    line_cogs: Decimal
    fefo_overridden: bool
    override_reason: str | None


def _allocate_from_batch_lots(
    *,
    batch: BatchCandidate,
    quantity_needed: Decimal,
    fefo_overridden: bool,
    override_reason: str | None,
) -> list[AllocatedLotSlice]:
    """Consume oldest purchase receipt lots first (FIFO), then explicit adjustment surplus."""
    sorted_lots = sorted(
        (lot for lot in batch.lots if lot.remaining_quantity > Decimal("0")),
        key=lambda lot: (lot.received_at, lot.created_at, str(lot.purchase_line_id)),
    )
    total_lot_qty = sum((lot.remaining_quantity for lot in sorted_lots), Decimal("0"))
    unlinked_avail = max(batch.unlinked_sellable_quantity, Decimal("0"))
    if total_lot_qty + unlinked_avail < quantity_needed:
        raise ConflictError(
            f"Batch '{batch.batch_number}' has insufficient receipt-lot balance "
            f"({total_lot_qty + unlinked_avail}) for FIFO COGS allocation ({quantity_needed}).",
            code="RECEIPT_LOT_MISMATCH",
        )

    slices: list[AllocatedLotSlice] = []
    remaining = quantity_needed
    for lot in sorted_lots:
        if remaining <= Decimal("0"):
            break
        take = min(remaining, lot.remaining_quantity)
        slices.append(
            AllocatedLotSlice(
                batch_id=batch.batch_id,
                batch_number=batch.batch_number,
                expiry_date=batch.expiry_date,
                purchase_line_id=lot.purchase_line_id,
                allocated_quantity=take,
                unit_cost=lot.unit_cost,
                line_cogs=quantize_money(take * lot.unit_cost),
                fefo_overridden=fefo_overridden,
                override_reason=override_reason,
            )
        )
        remaining -= take

    if remaining > Decimal("0"):
        take_unlinked = min(remaining, unlinked_avail)
        slices.append(
            AllocatedLotSlice(
                batch_id=batch.batch_id,
                batch_number=batch.batch_number,
                expiry_date=batch.expiry_date,
                purchase_line_id=None,
                allocated_quantity=take_unlinked,
                unit_cost=Decimal("0.0000"),
                line_cogs=Decimal("0.0000"),
                fefo_overridden=fefo_overridden,
                override_reason=override_reason,
            )
        )
        remaining -= take_unlinked
    return slices


def allocate_fefo_with_fifo_lots(
    *,
    requested_quantity: Decimal,
    batches: list[BatchCandidate],
    business_date: date,
    override_batch_id: UUID | None = None,
    override_reason: str | None = None,
) -> list[AllocatedLotSlice]:
    """Allocate sellable stock via FEFO across batches and FIFO across receipt lots."""
    if requested_quantity <= Decimal("0"):
        raise DomainValidationError("Requested sale quantity must be greater than zero.")

    if override_batch_id is not None:
        target = next((b for b in batches if b.batch_id == override_batch_id), None)
        if target is None:
            raise DomainValidationError(
                "Override batch does not belong to the requested medicine.",
                code="NO_ELIGIBLE_BATCH",
            )
        if target.status != BatchStatus.ACTIVE or is_batch_expired(
            target.expiry_date, business_date
        ):
            raise DomainValidationError(
                f"Override batch '{target.batch_number}' is expired or blocked.",
                code="NO_ELIGIBLE_BATCH",
            )
        if target.sellable_quantity < requested_quantity:
            raise DomainValidationError(
                f"Override batch '{target.batch_number}' has insufficient sellable stock "
                f"({target.sellable_quantity} < {requested_quantity}).",
                code="INSUFFICIENT_STOCK",
            )
        return _allocate_from_batch_lots(
            batch=target,
            quantity_needed=requested_quantity,
            fefo_overridden=True,
            override_reason=override_reason,
        )

    eligible = [
        b
        for b in batches
        if b.status == BatchStatus.ACTIVE
        and not is_batch_expired(b.expiry_date, business_date)
        and b.sellable_quantity > Decimal("0")
    ]
    # Deterministic FEFO order: earliest expiry, earliest receipt date, batch ID tie-breaker
    eligible.sort(key=lambda b: (b.expiry_date, b.received_date, str(b.batch_id)))

    total_sellable = sum((b.sellable_quantity for b in eligible), Decimal("0"))
    if total_sellable <= Decimal("0"):
        raise DomainValidationError(
            "No eligible sellable batches available (only expired, blocked, quarantined, "
            "or zero-stock batches exist).",
            code="NO_ELIGIBLE_BATCH",
        )
    if total_sellable < requested_quantity:
        raise DomainValidationError(
            f"Insufficient sellable stock: requested {requested_quantity}, "
            f"available {total_sellable}.",
            code="INSUFFICIENT_STOCK",
        )

    allocations: list[AllocatedLotSlice] = []
    remaining = requested_quantity
    for batch in eligible:
        if remaining <= Decimal("0"):
            break
        take_from_batch = min(remaining, batch.sellable_quantity)
        allocations.extend(
            _allocate_from_batch_lots(
                batch=batch,
                quantity_needed=take_from_batch,
                fefo_overridden=False,
                override_reason=None,
            )
        )
        remaining -= take_from_batch

    return allocations
