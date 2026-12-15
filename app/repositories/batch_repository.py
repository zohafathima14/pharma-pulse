"""Repository for Batch queries and row-level locking."""

from datetime import date
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.enums import BatchStatus, PurchaseStatus
from app.models.medicine import Medicine
from app.models.purchase import Purchase, PurchaseLine
from app.repositories.pagination import (
    contains_ilike_pattern,
    paginate_select,
    resolve_sort_order,
)

BATCH_SORT_COLUMNS = {
    "expiry_date": Batch.expiry_date,
    "received_date": Batch.received_date,
    "batch_number": Batch.batch_number,
    "sellable_quantity": Batch.sellable_quantity,
    "created_at": Batch.created_at,
}


class BatchRepository:
    """Encapsulates Batch queries and PostgreSQL row-level locking."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _is_postgres(self) -> bool:
        return self.db.get_bind().dialect.name == "postgresql"

    def get_by_id(self, batch_id: UUID, *, for_update: bool = False) -> Batch | None:
        """Fetch a batch by primary key."""
        stmt = select(Batch).where(Batch.id == batch_id)
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def lock_medicine(self, medicine_id: UUID) -> Medicine | None:
        """Fetch and optionally row-lock a Medicine on Postgres to serialize new-batch creation."""
        stmt = select(Medicine).where(Medicine.id == medicine_id)
        if self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_medicine_and_batch_number(
        self,
        medicine_id: UUID,
        batch_number: str,
        *,
        for_update: bool = False,
    ) -> Batch | None:
        """Lookup canonical batch by (medicine_id, case-insensitive batch_number)."""
        normalized = batch_number.strip().lower()
        stmt = select(Batch).where(
            Batch.medicine_id == medicine_id,
            func.lower(Batch.batch_number) == normalized,
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def add(self, batch: Batch) -> Batch:
        """Stage a new Batch in the current session."""
        self.db.add(batch)
        self.db.flush()
        return batch

    def list_batches(
        self,
        *,
        page: int,
        page_size: int,
        medicine_id: UUID | None = None,
        supplier_id: UUID | None = None,
        status: BatchStatus | None = None,
        batch_number: str | None = None,
        expired_only: bool | None = None,
        business_date: date | None = None,
        sort_by: str = "expiry_date",
        sort_dir: str = "asc",
    ) -> tuple[list[Batch], int]:
        """Filter, sort, and paginate batch inventory (read-only)."""
        stmt: Select[tuple[Batch]] = select(Batch)

        if medicine_id is not None:
            stmt = stmt.where(Batch.medicine_id == medicine_id)
        if supplier_id is not None:
            stmt = stmt.where(Batch.supplier_id == supplier_id)
        if status is not None:
            stmt = stmt.where(Batch.status == status)
        if batch_number and batch_number.strip():
            stmt = stmt.where(
                Batch.batch_number.ilike(contains_ilike_pattern(batch_number), escape="\\")
            )
        if expired_only is True and business_date is not None:
            stmt = stmt.where(Batch.expiry_date < business_date)
        elif expired_only is False and business_date is not None:
            stmt = stmt.where(Batch.expiry_date >= business_date)

        order_clause = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=BATCH_SORT_COLUMNS,
            default_column=Batch.expiry_date,
        )
        stmt = stmt.order_by(order_clause, Batch.received_date.asc(), Batch.id.asc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)

    def list_batches_for_medicine_allocation(
        self,
        medicine_id: UUID,
        *,
        for_update: bool = False,
    ) -> list[Batch]:
        """Return medicine batches in deterministic FEFO order; lock rows on Postgres."""
        stmt = (
            select(Batch)
            .where(Batch.medicine_id == medicine_id)
            .order_by(Batch.expiry_date.asc(), Batch.received_date.asc(), Batch.id.asc())
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return list(self.db.scalars(stmt).all())

    def get_fifo_receipt_lots(
        self,
        batch_ids: list[UUID],
        *,
        for_update: bool = False,
    ) -> list[tuple[PurchaseLine, Purchase]]:
        """Return unconsumed PurchaseLine lots for given batches in strict FIFO order."""
        if not batch_ids:
            return []
        stmt = (
            select(PurchaseLine, Purchase)
            .join(Purchase, PurchaseLine.purchase_id == Purchase.id)
            .where(
                PurchaseLine.batch_id.in_(batch_ids),
                Purchase.status == PurchaseStatus.RECEIVED,
                PurchaseLine.remaining_quantity > 0,
            )
            .order_by(
                Purchase.received_at.asc(),
                PurchaseLine.created_at.asc(),
                PurchaseLine.id.asc(),
            )
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update(of=PurchaseLine)
        return [(row[0], row[1]) for row in self.db.execute(stmt).all()]
