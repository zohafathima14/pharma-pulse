"""Repository for Sale, SaleLine, and SaleAllocation queries and locking."""

from datetime import date
from uuid import UUID

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import SaleStatus
from app.models.sale import Sale, SaleAllocation, SaleLine
from app.repositories.pagination import (
    contains_ilike_pattern,
    paginate_select,
    resolve_sort_order,
)

SALE_SORT_COLUMNS = {
    "sale_date": Sale.sale_date,
    "sale_reference": Sale.sale_reference,
    "status": Sale.status,
    "grand_total": Sale.grand_total,
    "created_at": Sale.created_at,
    "posted_at": Sale.posted_at,
}


class SaleRepository:
    """Encapsulates Sale queries with dialect-aware row locking."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _is_postgres(self) -> bool:
        return self.db.get_bind().dialect.name == "postgresql"

    def get_by_id(self, sale_id: UUID, *, for_update: bool = False) -> Sale | None:
        """Fetch a sale with its lines and allocations; optionally lock on Postgres."""
        stmt = (
            select(Sale)
            .options(selectinload(Sale.lines).selectinload(SaleLine.allocations))
            .where(Sale.id == sale_id)
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_reference(self, sale_reference: str) -> Sale | None:
        """Lookup sale by case-insensitive sale_reference."""
        normalized = sale_reference.strip().lower()
        stmt = select(Sale).where(func.lower(Sale.sale_reference) == normalized)
        return self.db.scalar(stmt)

    def get_line_by_id(self, sale_id: UUID, line_id: UUID) -> SaleLine | None:
        """Fetch a specific line belonging to a sale."""
        stmt = (
            select(SaleLine)
            .options(selectinload(SaleLine.allocations))
            .where(SaleLine.id == line_id, SaleLine.sale_id == sale_id)
        )
        return self.db.scalar(stmt)

    def get_allocations_for_sale(self, sale_id: UUID) -> list[SaleAllocation]:
        """Return all batch/lot allocations for a sale ordered by line & creation."""
        stmt = (
            select(SaleAllocation)
            .join(SaleLine, SaleAllocation.sale_line_id == SaleLine.id)
            .where(SaleLine.sale_id == sale_id)
            .order_by(SaleLine.created_at.asc(), SaleAllocation.created_at.asc())
        )
        return list(self.db.scalars(stmt).all())

    def add(self, sale: Sale) -> Sale:
        """Stage a new Sale (and its lines) in the current session."""
        self.db.add(sale)
        self.db.flush()
        return sale

    def list_sales(
        self,
        *,
        page: int,
        page_size: int,
        status: SaleStatus | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        created_by: UUID | None = None,
        search: str | None = None,
        sort_by: str = "sale_date",
        sort_dir: str = "desc",
    ) -> tuple[list[Sale], int]:
        """Filter, search, sort, and paginate sales."""
        stmt: Select[tuple[Sale]] = select(Sale).options(
            selectinload(Sale.lines).selectinload(SaleLine.allocations)
        )

        if status is not None:
            stmt = stmt.where(Sale.status == status)
        if date_from is not None:
            stmt = stmt.where(Sale.sale_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(Sale.sale_date <= date_to)
        if created_by is not None:
            stmt = stmt.where(Sale.created_by == created_by)
        if search and search.strip():
            pattern = contains_ilike_pattern(search)
            stmt = stmt.where(
                or_(
                    Sale.sale_reference.ilike(pattern, escape="\\"),
                    Sale.customer_name.ilike(pattern, escape="\\"),
                    Sale.customer_phone.ilike(pattern, escape="\\"),
                )
            )

        order_clause = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=SALE_SORT_COLUMNS,
            default_column=Sale.sale_date,
        )
        stmt = stmt.order_by(order_clause, Sale.created_at.desc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)
