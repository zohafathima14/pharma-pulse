"""Repository for immutable StockLedger entries and reconciliation queries."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import InventoryBucket, SaleStatus
from app.models.sale import Sale, SaleAllocation, SaleLine
from app.models.sale_return import SaleReturnAllocation, SaleReturnLine
from app.models.stock_adjustment import StockAdjustment
from app.models.stock_ledger import StockLedger


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


class StockLedgerRepository:
    """Encapsulates append-only StockLedger inserts and reconciliation queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def append(self, entry: StockLedger) -> StockLedger:
        """Append a new immutable ledger movement with strictly monotonic batch timestamp."""
        base_ts = _ensure_utc(entry.created_at) if entry.created_at else datetime.now(UTC)
        latest_ts = self.db.scalar(
            select(func.max(StockLedger.created_at)).where(StockLedger.batch_id == entry.batch_id)
        )
        if latest_ts is not None:
            latest_utc = _ensure_utc(latest_ts)
            if base_ts <= latest_utc:
                base_ts = latest_utc + timedelta(microseconds=1)
        entry.created_at = base_ts

        self.db.add(entry)
        self.db.flush()
        return entry

    def sum_bucket_balance(self, batch_id: UUID, bucket: InventoryBucket) -> Decimal:
        """Recompute net quantity from immutable ledger entries for a batch bucket."""
        stmt = select(func.coalesce(func.sum(StockLedger.quantity_change), 0)).where(
            StockLedger.batch_id == batch_id,
            StockLedger.inventory_bucket == bucket,
        )
        value = self.db.scalar(stmt)
        return Decimal(str(value or 0))

    def get_unlinked_sellable_balance(self, batch_id: UUID) -> Decimal:
        """Return remaining SELLABLE surplus created by explicit adjustments (not receipt lots).

        Formula:
            unlinked_adj_net - unlinked_sold (POSTED sales) + unlinked_restocked (resale approved)
        """
        adj_net = Decimal(
            str(
                self.db.scalar(
                    select(
                        func.coalesce(func.sum(StockAdjustment.unlinked_lot_quantity_delta), 0)
                    ).where(StockAdjustment.batch_id == batch_id)
                )
                or 0
            )
        )
        sold_unlinked = Decimal(
            str(
                self.db.scalar(
                    select(func.coalesce(func.sum(SaleAllocation.allocated_quantity), 0))
                    .join(SaleLine, SaleAllocation.sale_line_id == SaleLine.id)
                    .join(Sale, SaleLine.sale_id == Sale.id)
                    .where(
                        SaleAllocation.batch_id == batch_id,
                        SaleAllocation.purchase_line_id.is_(None),
                        Sale.status == SaleStatus.POSTED,
                    )
                )
                or 0
            )
        )
        restocked_unlinked = Decimal(
            str(
                self.db.scalar(
                    select(func.coalesce(func.sum(SaleReturnAllocation.restocked_quantity), 0))
                    .join(
                        SaleReturnLine,
                        SaleReturnAllocation.sale_return_line_id == SaleReturnLine.id,
                    )
                    .where(
                        SaleReturnLine.batch_id == batch_id,
                        SaleReturnAllocation.purchase_line_id.is_(None),
                    )
                )
                or 0
            )
        )
        return adj_net - sold_unlinked + restocked_unlinked

    def list_for_batch(self, batch_id: UUID) -> list[StockLedger]:
        """Return chronological stock movements for a batch."""
        stmt = (
            select(StockLedger)
            .where(StockLedger.batch_id == batch_id)
            .order_by(StockLedger.created_at.asc(), StockLedger.id.asc())
        )
        return list(self.db.scalars(stmt).all())
