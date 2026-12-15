"""Repository for Supplier master records with search, filtering, and ref checks."""

from uuid import UUID

from sqlalchemy import Select, exists, or_, select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.purchase import Purchase
from app.models.supplier import Supplier
from app.repositories.pagination import (
    contains_ilike_pattern,
    paginate_select,
    resolve_sort_order,
)

SUPPLIER_SORT_COLUMNS = {
    "name": Supplier.name,
    "created_at": Supplier.created_at,
    "updated_at": Supplier.updated_at,
}


class SupplierRepository:
    """Encapsulates Supplier database queries and reference safety checks."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, supplier_id: UUID) -> Supplier | None:
        """Fetch a supplier by ID."""
        return self.db.get(Supplier, supplier_id)

    def add(self, supplier: Supplier) -> Supplier:
        """Stage a new Supplier in the current session."""
        self.db.add(supplier)
        self.db.flush()
        return supplier

    def list_suppliers(
        self,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        is_active: bool | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
    ) -> tuple[list[Supplier], int]:
        """Search by name/contact details, filter by active status, sort, and paginate."""
        stmt: Select[tuple[Supplier]] = select(Supplier)

        if search and search.strip():
            pattern = contains_ilike_pattern(search)
            stmt = stmt.where(
                or_(
                    Supplier.name.ilike(pattern, escape="\\"),
                    Supplier.contact_person.ilike(pattern, escape="\\"),
                    Supplier.phone.ilike(pattern, escape="\\"),
                    Supplier.email.ilike(pattern, escape="\\"),
                )
            )
        if is_active is not None:
            stmt = stmt.where(Supplier.is_active.is_(is_active))

        order_clause = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=SUPPLIER_SORT_COLUMNS,
            default_column=Supplier.name,
        )
        stmt = stmt.order_by(order_clause, Supplier.created_at.desc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)

    def is_referenced(self, supplier_id: UUID) -> bool:
        """Return True if the supplier is referenced by purchase history or batches."""
        for model in (Purchase, Batch):
            has_ref = self.db.scalar(select(exists().where(model.supplier_id == supplier_id)))
            if has_ref:
                return True
        return False

    def delete(self, supplier: Supplier) -> None:
        """Delete an unreferenced supplier record."""
        self.db.delete(supplier)
        self.db.flush()
