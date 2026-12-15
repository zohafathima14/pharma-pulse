"""Repository for Purchase and PurchaseLine persistence and locking."""

from datetime import date
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import PurchaseStatus
from app.models.purchase import Purchase, PurchaseLine
from app.repositories.pagination import (
    contains_ilike_pattern,
    paginate_select,
    resolve_sort_order,
)

PURCHASE_SORT_COLUMNS = {
    "purchase_date": Purchase.purchase_date,
    "purchase_reference": Purchase.purchase_reference,
    "invoice_reference": Purchase.invoice_reference,
    "status": Purchase.status,
    "total_amount": Purchase.total_amount,
    "created_at": Purchase.created_at,
    "received_at": Purchase.received_at,
}


class PurchaseRepository:
    """Encapsulates Purchase and PurchaseLine queries with dialect-aware locking."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _is_postgres(self) -> bool:
        return self.db.get_bind().dialect.name == "postgresql"

    def get_by_id(self, purchase_id: UUID, *, for_update: bool = False) -> Purchase | None:
        """Fetch a purchase with its lines; optionally lock the purchase row on Postgres."""
        stmt = (
            select(Purchase).options(selectinload(Purchase.lines)).where(Purchase.id == purchase_id)
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_reference(self, purchase_reference: str) -> Purchase | None:
        """Lookup purchase by case-insensitive purchase_reference."""
        normalized = purchase_reference.strip().lower()
        stmt = select(Purchase).where(func.lower(Purchase.purchase_reference) == normalized)
        return self.db.scalar(stmt)

    def get_by_supplier_invoice(
        self,
        supplier_id: UUID,
        invoice_reference: str,
    ) -> Purchase | None:
        """Lookup purchase by supplier + invoice_reference."""
        normalized = invoice_reference.strip().lower()
        stmt = select(Purchase).where(
            Purchase.supplier_id == supplier_id,
            func.lower(Purchase.invoice_reference) == normalized,
        )
        return self.db.scalar(stmt)

    def get_line_by_id(self, purchase_id: UUID, line_id: UUID) -> PurchaseLine | None:
        """Fetch a specific line belonging to the given purchase."""
        stmt = select(PurchaseLine).where(
            PurchaseLine.id == line_id,
            PurchaseLine.purchase_id == purchase_id,
        )
        return self.db.scalar(stmt)

    def add(self, purchase: Purchase) -> Purchase:
        """Persist a new Purchase (and staged lines) in the session."""
        self.db.add(purchase)
        self.db.flush()
        return purchase

    def list_purchases(
        self,
        *,
        page: int,
        page_size: int,
        supplier_id: UUID | None = None,
        status: PurchaseStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        search: str | None = None,
        sort_by: str = "purchase_date",
        sort_dir: str = "desc",
    ) -> tuple[list[Purchase], int]:
        """Filter, search, sort, and paginate purchases."""
        stmt: Select[tuple[Purchase]] = select(Purchase).options(selectinload(Purchase.lines))

        if supplier_id is not None:
            stmt = stmt.where(Purchase.supplier_id == supplier_id)
        if status is not None:
            stmt = stmt.where(Purchase.status == status)
        if date_from is not None:
            stmt = stmt.where(Purchase.purchase_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Purchase.purchase_date <= date_to)
        if search and search.strip():
            pattern = contains_ilike_pattern(search)
            stmt = stmt.where(
                or_(
                    Purchase.purchase_reference.ilike(pattern, escape="\\"),
                    Purchase.invoice_reference.ilike(pattern, escape="\\"),
                )
            )

        order_clause = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=PURCHASE_SORT_COLUMNS,
            default_column=Purchase.purchase_date,
        )
        stmt = stmt.order_by(order_clause, Purchase.created_at.desc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)
