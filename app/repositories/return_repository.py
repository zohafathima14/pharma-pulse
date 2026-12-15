"""Repositories for customer sale returns, return inspections, and supplier returns."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.enums import ReturnApprovalStatus
from app.models.sale_return import (
    ReturnInspection,
    SaleReturn,
    SaleReturnAllocation,
    SaleReturnLine,
)
from app.models.supplier_return import SupplierReturn, SupplierReturnLine
from app.repositories.pagination import paginate_select, resolve_sort_order

SALE_RETURN_SORT_COLUMNS = {
    "return_date": SaleReturn.return_date,
    "return_reference": SaleReturn.return_reference,
    "approval_status": SaleReturn.approval_status,
    "created_at": SaleReturn.created_at,
}

SUPPLIER_RETURN_SORT_COLUMNS = {
    "return_date": SupplierReturn.return_date,
    "return_reference": SupplierReturn.return_reference,
    "created_at": SupplierReturn.created_at,
}


class SaleReturnRepository:
    """Encapsulates SaleReturn, SaleReturnLine, and ReturnInspection queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _is_postgres(self) -> bool:
        return self.db.get_bind().dialect.name == "postgresql"

    def get_by_id(self, return_id: UUID, *, for_update: bool = False) -> SaleReturn | None:
        """Load a customer sale return with lines, lot allocations, and inspections."""
        stmt = (
            select(SaleReturn)
            .options(
                selectinload(SaleReturn.lines).selectinload(SaleReturnLine.return_allocations),
                selectinload(SaleReturn.inspections),
            )
            .where(SaleReturn.id == return_id)
        )
        if for_update and self._is_postgres():
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_reference(self, return_reference: str) -> SaleReturn | None:
        """Lookup sale return by case-insensitive return_reference."""
        normalized = return_reference.strip().lower()
        stmt = select(SaleReturn).where(func.lower(SaleReturn.return_reference) == normalized)
        return self.db.scalar(stmt)

    def add(self, sale_return: SaleReturn) -> SaleReturn:
        """Persist a new SaleReturn aggregate in the current session."""
        self.db.add(sale_return)
        self.db.flush()
        return sale_return

    def list_for_sale(
        self,
        sale_id: UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        approval_status: ReturnApprovalStatus | None = None,
        sort_by: str = "return_date",
        sort_dir: str = "desc",
    ) -> tuple[list[SaleReturn], int]:
        """List customer returns for a specific sale with pagination."""
        stmt = (
            select(SaleReturn)
            .options(selectinload(SaleReturn.lines).selectinload(SaleReturnLine.return_allocations))
            .where(SaleReturn.original_sale_id == sale_id)
        )
        if approval_status is not None:
            stmt = stmt.where(SaleReturn.approval_status == approval_status)
        order_expr = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=SALE_RETURN_SORT_COLUMNS,
            default_column=SaleReturn.return_date,
        )
        stmt = stmt.order_by(order_expr, SaleReturn.created_at.desc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)

    def sum_returned_qty_by_sale_allocation(self, sale_allocation_id: UUID) -> Decimal:
        """Return total quantity already returned against a specific SaleAllocation row."""
        stmt = select(func.coalesce(func.sum(SaleReturnAllocation.quantity), 0)).where(
            SaleReturnAllocation.sale_allocation_id == sale_allocation_id
        )
        value = self.db.scalar(stmt)
        return Decimal(str(value or 0))

    def sum_returned_qty_by_line_and_batch(self, sale_line_id: UUID, batch_id: UUID) -> Decimal:
        """Return cumulative quantity previously returned for (sale_line_id, batch_id)."""
        stmt = select(func.coalesce(func.sum(SaleReturnLine.returned_quantity), 0)).where(
            SaleReturnLine.original_sale_line_id == sale_line_id,
            SaleReturnLine.batch_id == batch_id,
        )
        value = self.db.scalar(stmt)
        return Decimal(str(value or 0))

    def sum_line_returned_financials(
        self, sale_line_id: UUID
    ) -> tuple[Decimal, Decimal, Decimal, Decimal]:
        """Return cumulative returned quantity, refund_subtotal, refund_tax, and refund_total."""
        stmt = select(
            func.coalesce(func.sum(SaleReturnLine.returned_quantity), 0),
            func.coalesce(func.sum(SaleReturnLine.refund_subtotal), 0),
            func.coalesce(func.sum(SaleReturnLine.refund_tax), 0),
            func.coalesce(func.sum(SaleReturnLine.refund_total), 0),
        ).where(SaleReturnLine.original_sale_line_id == sale_line_id)
        row = self.db.execute(stmt).one()
        return (
            Decimal(str(row[0] or 0)),
            Decimal(str(row[1] or 0)),
            Decimal(str(row[2] or 0)),
            Decimal(str(row[3] or 0)),
        )

    def add_inspection(self, inspection: ReturnInspection) -> ReturnInspection:
        """Stage a new ReturnInspection log entry."""
        self.db.add(inspection)
        self.db.flush()
        return inspection


class SupplierReturnRepository:
    """Encapsulates SupplierReturn and SupplierReturnLine queries."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, supplier_return_id: UUID) -> SupplierReturn | None:
        """Load a supplier return with its lines."""
        stmt = (
            select(SupplierReturn)
            .options(selectinload(SupplierReturn.lines))
            .where(SupplierReturn.id == supplier_return_id)
        )
        return self.db.scalar(stmt)

    def get_by_reference(self, return_reference: str) -> SupplierReturn | None:
        """Lookup supplier return by case-insensitive return_reference."""
        normalized = return_reference.strip().lower()
        stmt = select(SupplierReturn).where(
            func.lower(SupplierReturn.return_reference) == normalized
        )
        return self.db.scalar(stmt)

    def add(self, supplier_return: SupplierReturn) -> SupplierReturn:
        """Persist a new SupplierReturn and its lines."""
        self.db.add(supplier_return)
        self.db.flush()
        return supplier_return

    def list_for_purchase(
        self,
        purchase_id: UUID,
        *,
        page: int = 1,
        page_size: int = 25,
        date_from: date | None = None,
        date_to: date | None = None,
        sort_by: str = "return_date",
        sort_dir: str = "desc",
    ) -> tuple[list[SupplierReturn], int]:
        """List supplier returns for a specific purchase with pagination."""
        stmt = (
            select(SupplierReturn)
            .options(selectinload(SupplierReturn.lines))
            .where(SupplierReturn.purchase_id == purchase_id)
        )
        if date_from is not None:
            stmt = stmt.where(SupplierReturn.return_date >= date_from)
        if date_to is not None:
            stmt = stmt.where(SupplierReturn.return_date <= date_to)
        order_expr = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=SUPPLIER_RETURN_SORT_COLUMNS,
            default_column=SupplierReturn.return_date,
        )
        stmt = stmt.order_by(order_expr, SupplierReturn.created_at.desc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)

    def list_lines_for_purchase_line(self, purchase_line_id: UUID) -> list[SupplierReturnLine]:
        """List all supplier return lines referencing a specific purchase line."""
        stmt = select(SupplierReturnLine).where(
            SupplierReturnLine.purchase_line_id == purchase_line_id
        )
        return list(self.db.scalars(stmt).all())
