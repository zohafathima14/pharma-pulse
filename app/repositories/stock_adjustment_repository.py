"""Repository for manual stock adjustments."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import AdjustmentType, InventoryBucket
from app.models.stock_adjustment import StockAdjustment
from app.repositories.pagination import paginate_select, resolve_sort_order

ADJUSTMENT_SORT_COLUMNS = {
    "created_at": StockAdjustment.created_at,
    "adjustment_reference": StockAdjustment.adjustment_reference,
    "adjustment_type": StockAdjustment.adjustment_type,
    "quantity": StockAdjustment.quantity,
}


class StockAdjustmentRepository:
    """Encapsulates queries and persistence for StockAdjustment records."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, adjustment_id: UUID) -> StockAdjustment | None:
        """Fetch a stock adjustment by primary key."""
        return self.db.get(StockAdjustment, adjustment_id)

    def get_by_reference(self, adjustment_reference: str) -> StockAdjustment | None:
        """Lookup a stock adjustment by case-insensitive reference."""
        normalized = adjustment_reference.strip().lower()
        stmt = select(StockAdjustment).where(
            func.lower(StockAdjustment.adjustment_reference) == normalized
        )
        return self.db.scalar(stmt)

    def add(self, adjustment: StockAdjustment) -> StockAdjustment:
        """Stage a new StockAdjustment in the current session."""
        self.db.add(adjustment)
        self.db.flush()
        return adjustment

    def list_adjustments(
        self,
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
        """Filter, sort, and paginate manual stock adjustment history."""
        stmt = select(StockAdjustment)
        if medicine_id is not None:
            stmt = stmt.where(StockAdjustment.medicine_id == medicine_id)
        if batch_id is not None:
            stmt = stmt.where(StockAdjustment.batch_id == batch_id)
        if adjustment_type is not None:
            stmt = stmt.where(StockAdjustment.adjustment_type == adjustment_type)
        if inventory_bucket is not None:
            stmt = stmt.where(StockAdjustment.inventory_bucket == inventory_bucket)
        if date_from is not None:
            stmt = stmt.where(StockAdjustment.created_at >= date_from)
        if date_to is not None:
            stmt = stmt.where(StockAdjustment.created_at <= date_to)

        order_expr = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=ADJUSTMENT_SORT_COLUMNS,
            default_column=StockAdjustment.created_at,
        )
        stmt = stmt.order_by(order_expr, StockAdjustment.id.asc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)
