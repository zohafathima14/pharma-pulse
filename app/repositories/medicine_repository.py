"""Repository for Medicine master records with search, filtering, and ref checks."""

from uuid import UUID

from sqlalchemy import Select, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.batch import Batch
from app.models.medicine import Medicine
from app.models.purchase import PurchaseLine
from app.models.sale import SaleLine
from app.models.stock_ledger import StockLedger
from app.repositories.pagination import (
    contains_ilike_pattern,
    paginate_select,
    resolve_sort_order,
)

MEDICINE_SORT_COLUMNS = {
    "name": Medicine.name,
    "medicine_code": Medicine.medicine_code,
    "generic_name": Medicine.generic_name,
    "category": Medicine.category,
    "manufacturer": Medicine.manufacturer,
    "reorder_level": Medicine.reorder_level,
    "created_at": Medicine.created_at,
    "updated_at": Medicine.updated_at,
}


class MedicineRepository:
    """Encapsulates Medicine database queries and reference safety checks."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, medicine_id: UUID) -> Medicine | None:
        """Fetch a medicine by ID."""
        return self.db.get(Medicine, medicine_id)

    def get_by_code(self, medicine_code: str) -> Medicine | None:
        """Fetch a medicine by case-insensitive unique medicine_code."""
        normalized = medicine_code.strip().lower()
        stmt = select(Medicine).where(func.lower(Medicine.medicine_code) == normalized)
        return self.db.scalar(stmt)

    def add(self, medicine: Medicine) -> Medicine:
        """Stage a new Medicine in the current session."""
        self.db.add(medicine)
        self.db.flush()
        return medicine

    def list_medicines(
        self,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        category: str | None = None,
        manufacturer: str | None = None,
        is_active: bool | None = None,
        sort_by: str = "name",
        sort_dir: str = "asc",
    ) -> tuple[list[Medicine], int]:
        """Search, filter, sort, and paginate medicines."""
        stmt: Select[tuple[Medicine]] = select(Medicine)

        if search and search.strip():
            pattern = contains_ilike_pattern(search)
            stmt = stmt.where(
                or_(
                    Medicine.name.ilike(pattern, escape="\\"),
                    Medicine.generic_name.ilike(pattern, escape="\\"),
                )
            )
        if category and category.strip():
            stmt = stmt.where(func.lower(Medicine.category) == category.strip().lower())
        if manufacturer and manufacturer.strip():
            stmt = stmt.where(func.lower(Medicine.manufacturer) == manufacturer.strip().lower())
        if is_active is not None:
            stmt = stmt.where(Medicine.is_active.is_(is_active))

        order_clause = resolve_sort_order(
            sort_by=sort_by,
            sort_dir=sort_dir,
            allowed_columns=MEDICINE_SORT_COLUMNS,
            default_column=Medicine.name,
        )
        stmt = stmt.order_by(order_clause, Medicine.medicine_code.asc())
        return paginate_select(self.db, stmt, page=page, page_size=page_size)

    def is_referenced(self, medicine_id: UUID) -> bool:
        """Return True if the medicine is referenced by batches or transaction history."""
        for model in (Batch, PurchaseLine, SaleLine, StockLedger):
            has_ref = self.db.scalar(select(exists().where(model.medicine_id == medicine_id)))
            if has_ref:
                return True
        return False

    def delete(self, medicine: Medicine) -> None:
        """Delete an unreferenced medicine record."""
        self.db.delete(medicine)
        self.db.flush()
