"""Unit tests for FEFO across batches, FIFO within batch lots, and sale financials."""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.exceptions import DomainValidationError
from app.domain.fefo import (
    BatchCandidate,
    ReceiptLotCandidate,
    allocate_fefo_with_fifo_lots,
)
from app.domain.pricing import calculate_sale_financials
from app.models.enums import BatchStatus, DiscountType


def _lot(qty: str, cost: str, day: int) -> ReceiptLotCandidate:
    ts = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    return ReceiptLotCandidate(
        purchase_line_id=uuid4(),
        remaining_quantity=Decimal(qty),
        unit_cost=Decimal(cost),
        received_at=ts,
        created_at=ts,
    )


def test_fefo_sorts_earliest_expiry_and_excludes_expired_and_blocked() -> None:
    """FEFO picks earliest non-expired ACTIVE batch and skips expired/blocked batches."""
    business_date = date(2026, 12, 13)
    expired_batch = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-EXP",
        expiry_date=date(2026, 12, 12),
        received_date=date(2026, 1, 1),
        status=BatchStatus.ACTIVE,
        sellable_quantity=Decimal("50.000"),
        lots=(_lot("50.000", "10.0000", 1),),
    )
    blocked_batch = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-BLK",
        expiry_date=date(2026, 12, 20),
        received_date=date(2026, 1, 2),
        status=BatchStatus.BLOCKED,
        sellable_quantity=Decimal("50.000"),
        lots=(_lot("50.000", "10.0000", 2),),
    )
    earlier_ok = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-EARLY",
        expiry_date=date(2026, 12, 13),  # boundary: equal to business_date -> still eligible!
        received_date=date(2026, 2, 1),
        status=BatchStatus.ACTIVE,
        sellable_quantity=Decimal("4.000"),
        lots=(_lot("4.000", "15.0000", 3),),
    )
    later_ok = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-LATER",
        expiry_date=date(2027, 3, 1),
        received_date=date(2026, 2, 5),
        status=BatchStatus.ACTIVE,
        sellable_quantity=Decimal("10.000"),
        lots=(_lot("10.000", "20.0000", 4),),
    )

    slices = allocate_fefo_with_fifo_lots(
        requested_quantity=Decimal("7.000"),
        batches=[later_ok, blocked_batch, expired_batch, earlier_ok],
        business_date=business_date,
    )
    assert [(s.batch_number, s.allocated_quantity) for s in slices] == [
        ("B-EARLY", Decimal("4.000")),
        ("B-LATER", Decimal("3.000")),
    ]
    assert sum(s.line_cogs for s in slices) == Decimal("120.0000")


def test_intra_batch_fifo_consumes_oldest_receipt_lot_first() -> None:
    """Within one batch, oldest PurchaseLine lot is consumed first for exact COGS."""
    lot_old = _lot("5.000", "40.0000", 1)
    lot_new = _lot("10.000", "60.0000", 5)
    batch = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-MULTI-LOT",
        expiry_date=date(2027, 6, 30),
        received_date=date(2026, 12, 1),
        status=BatchStatus.ACTIVE,
        sellable_quantity=Decimal("15.000"),
        lots=(lot_new, lot_old),  # intentionally unsorted input
    )

    slices = allocate_fefo_with_fifo_lots(
        requested_quantity=Decimal("8.000"),
        batches=[batch],
        business_date=date(2026, 12, 13),
    )
    assert len(slices) == 2
    assert slices[0].purchase_line_id == lot_old.purchase_line_id
    assert slices[0].allocated_quantity == Decimal("5.000")
    assert slices[0].line_cogs == Decimal("200.0000")

    assert slices[1].purchase_line_id == lot_new.purchase_line_id
    assert slices[1].allocated_quantity == Decimal("3.000")
    assert slices[1].line_cogs == Decimal("180.0000")


def test_insufficient_and_no_eligible_batch_errors() -> None:
    """Allocator distinguishes no-eligible-batch vs insufficient-stock."""
    with pytest.raises(DomainValidationError, match="No eligible"):
        allocate_fefo_with_fifo_lots(
            requested_quantity=Decimal("1.000"),
            batches=[],
            business_date=date(2026, 12, 13),
        )

    batch = BatchCandidate(
        batch_id=uuid4(),
        batch_number="B-LOW",
        expiry_date=date(2027, 1, 1),
        received_date=date(2026, 12, 1),
        status=BatchStatus.ACTIVE,
        sellable_quantity=Decimal("2.000"),
        lots=(_lot("2.000", "10.0000", 1),),
    )
    with pytest.raises(DomainValidationError, match="Insufficient sellable stock"):
        allocate_fefo_with_fifo_lots(
            requested_quantity=Decimal("5.000"),
            batches=[batch],
            business_date=date(2026, 12, 13),
        )


def test_sale_financials_distinguishes_revenue_gst_cogs_and_gross_profit() -> None:
    """Revenue excludes GST; gross_profit = revenue_excl_tax - total_cogs."""
    fin = calculate_sale_financials(
        line_totals=[Decimal("1120.0000")],
        line_taxes=[Decimal("120.0000")],
        line_discounts=[Decimal("50.0000")],
        header_discount_type=DiscountType.NONE,
        header_discount_value=Decimal("0.0000"),
        total_cogs=Decimal("700.0000"),
    )
    assert fin.revenue_excl_tax == Decimal("1000.0000")
    assert fin.tax_amount == Decimal("120.0000")
    assert fin.discount_amount == Decimal("50.0000")
    assert fin.grand_total == Decimal("1120.0000")
    assert fin.total_cogs == Decimal("700.0000")
    assert fin.gross_profit == Decimal("300.0000")
